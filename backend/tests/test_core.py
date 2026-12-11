import io, datetime as dt
from decimal import Decimal as D
from conftest import login, batch_of
from app.services.composition import parse_composition, composition_key


# ---------- composition (deterministic exact matching) ----------
def test_composition_parsing_and_units():
    a = parse_composition("Paracetamol 0.65 g")
    b = parse_composition("Paracetamol 650 mg")
    assert composition_key(a, "tablet", "oral", "immediate") == composition_key(b, "tablet", "oral", "immediate")
    assert composition_key(b, "tablet", "oral", "immediate") != composition_key(b, "tablet", "oral", "extended")
    assert composition_key(parse_composition("Paracetamol 500 mg"), "tablet", "oral", "immediate") != composition_key(b, "tablet", "oral", "immediate")
    # combination order must not matter
    x = composition_key(parse_composition("A 5 mg + B 10 mg"), "tablet", "oral", "immediate")
    y = composition_key(parse_composition("B 10 mg + A 5 mg"), "tablet", "oral", "immediate")
    assert x == y


def test_bad_composition_rejected(client, inventory_h=None):
    import pytest
    with pytest.raises(ValueError):
        parse_composition("not a composition")


# ---------- auth & tenant isolation ----------
def test_login_required_and_wrong_password(client):
    assert client.get("/api/medicines").status_code == 401
    r = client.post("/api/auth/login", json={"email": "owner@demo.local", "password": "nope"})
    assert r.status_code == 401


def test_tenant_isolation(client, admin, owner):
    r = client.post("/api/admin/tenants", headers=admin, json={"name": "Other Pharmacy", "owner_email": "o@other.local", "owner_name": "Other", "owner_password": "Other@12345!!", "plan_code": "professional"})
    assert r.status_code == 200
    other = login_other(client)
    # other tenant sees none of the demo catalogue
    assert client.get("/api/medicines", headers=other).json() == []
    # and cannot fetch a demo medicine, batch, or invoice by id
    demo_med = client.get("/api/medicines", headers=owner).json()[0]["id"]
    assert client.get(f"/api/alternatives?medicine_id={demo_med}", headers=other).status_code == 404
    demo_batch = batch_of(client, owner, "Febrinil 650 Tablet")["batch_id"]
    assert client.post("/api/inventory/adjust", headers=other, json={"batch_id": demo_batch, "qty_delta": 5, "reason": "attack"}).status_code in (403, 404)
    assert client.get("/api/inventory", headers=other).json()["batches"] == []


def login_other(client):
    r = client.post("/api/auth/login", json={"email": "o@other.local", "password": "Other@12345!!"})
    return {"Authorization": "Bearer " + r.json()["access_token"]}


def test_permissions(client, billing):
    # billing role cannot create medicines or adjust stock or view finance
    assert client.post("/api/medicines", headers=billing, json={"name": "X", "composition": "A 5 mg", "mrp": 5}).status_code == 403
    assert client.get("/api/finance/reconcile", headers=billing).status_code == 403
    assert client.get("/api/admin/tenants", headers=billing).status_code == 403


def test_suspended_tenant_blocked(client, admin, owner):
    tid = client.get("/api/admin/tenants", headers=admin).json()[0]["id"]
    client.patch(f"/api/admin/tenants/{tid}/status", headers=admin, json={"status": "suspended"})
    assert client.get("/api/medicines", headers=owner).status_code == 403
    client.patch(f"/api/admin/tenants/{tid}/status", headers=admin, json={"status": "active"})
    assert client.get("/api/medicines", headers=owner).status_code == 200


# ---------- alternatives ----------
def test_exact_and_brand_alternatives(client, billing):
    r = client.get("/api/alternatives", headers=billing, params={"q": "Febrinil 650"})
    assert r.status_code == 200
    d = r.json()
    assert d["requested"]["name"] == "Febrinil 650 Tablet"
    exact = {x["name"] for x in d["exact_composition"]}
    assert exact == {"Calmex 650 Tablet", "Paraglo 650 Tablet", "Tempro 650 Tablet"}  # 500 mg must never appear
    brands = d["brand_alternatives"]
    # Tempro has zero stock, so it is not offered as an in-store brand alternative
    assert {x["name"] for x in brands} == {"Calmex 650 Tablet", "Paraglo 650 Tablet"}
    assert [x["name"] for x in brands] == ["Paraglo 650 Tablet", "Calmex 650 Tablet"]  # cheapest first
    paraglo = brands[0]
    assert paraglo["price_difference"] == "8.00" and paraglo["saving_per_unit"] == "8.00"
    assert paraglo["available"] == 8
    assert all("Paracetamol 500" not in x["composition"] for x in brands)


def test_therapeutic_alternatives_separate_and_flagged(client, billing):
    d = client.get("/api/alternatives", headers=billing, params={"q": "Brufex 400"}).json()
    assert d["brand_alternatives"] == []  # no other ibuprofen brand
    ther = d["therapeutic_alternatives"]
    assert ther and all(t["requires_pharmacist_review"] for t in ther)
    assert all(t["composition"] != d["requested"]["composition"] for t in ther)


def test_fuzzy_search_tolerates_typos(client, billing):
    r = client.get("/api/medicines/search", headers=billing, params={"q": "febrnil 650"}).json()
    assert r and r[0]["name"] == "Febrinil 650 Tablet"


# ---------- billing ----------
def sale(client, h, lines, **kw):
    body = {"lines": lines, "payment_mode": "cash", **kw}
    return client.post("/api/sales", headers=h, json=body)


def test_sale_reduces_ledger_stock_and_calculates_gst_server_side(client, billing):
    b = batch_of(client, billing, "Febrinil 650 Tablet")
    r = sale(client, billing, [{"batch_id": b["batch_id"], "qty": 3, "discount_pct": 10}])
    assert r.status_code == 201, r.text
    inv = r.json()
    # MRP 30 x 3 = 90, 10% off = 81.00 (MRP inclusive of 12% GST)
    assert inv["gross"] == "90.00" and inv["discount"] == "9.00" and inv["total"] == "81.00"
    assert D(inv["taxable"]) + D(inv["gst"]) == D(inv["total"])
    assert inv["gst"] == "8.68"
    assert batch_of(client, billing, "Febrinil 650 Tablet")["qty"] == b["qty"] - 3
    led = client.get("/api/inventory/ledger", headers=billing, params={"batch_id": b["batch_id"]}).json()
    assert led[0]["reason"] == "sale" and led[0]["qty_delta"] == -3


def test_cannot_oversell_or_sell_expired(client, billing, owner):
    b = batch_of(client, billing, "Paraglo 650 Tablet")
    assert sale(client, billing, [{"batch_id": b["batch_id"], "qty": 9}]).status_code == 409
    # make a batch expired via a direct purchase refusal + DB tweak
    from app.db import SessionLocal
    from app.models import Batch
    with SessionLocal() as s:
        bb = s.get(Batch, b["batch_id"]); bb.expiry_date = dt.date.today() - dt.timedelta(days=1); s.commit()
    r = sale(client, billing, [{"batch_id": b["batch_id"], "qty": 1}])
    assert r.status_code == 409 and "expired" in r.json()["error"]


def test_discount_cap_and_duplicate_batch(client, billing):
    b = batch_of(client, billing, "Febrinil 650 Tablet")["batch_id"]
    assert sale(client, billing, [{"batch_id": b, "qty": 1, "discount_pct": 50}]).status_code == 422
    assert sale(client, billing, [{"batch_id": b, "qty": 1}, {"batch_id": b, "qty": 1}]).status_code == 422


def test_prescription_required_for_schedule_h(client, billing):
    b = batch_of(client, billing, "Glucomet 500 Tablet")["batch_id"]
    assert sale(client, billing, [{"batch_id": b, "qty": 1}]).status_code == 422
    assert sale(client, billing, [{"batch_id": b, "qty": 1}], rx_ref="RX-1001").status_code == 201


def test_idempotent_client_ref_prevents_duplicate_invoice(client, billing):
    b = batch_of(client, billing, "Febrinil 650 Tablet")
    r1 = sale(client, billing, [{"batch_id": b["batch_id"], "qty": 1}], client_ref="dev1-0001").json()
    r2 = sale(client, billing, [{"batch_id": b["batch_id"], "qty": 1}], client_ref="dev1-0001").json()
    assert r1["id"] == r2["id"] and r2["duplicate_submission"] is True
    assert batch_of(client, billing, "Febrinil 650 Tablet")["qty"] == b["qty"] - 1


def test_serious_alert_blocks_sale_until_pharmacist_reviews(client, billing, pharmacist):
    para = batch_of(client, billing, "Febrinil 650 Tablet")["batch_id"]
    azi = batch_of(client, billing, "Azimed 500 Tablet")["batch_id"]
    lines = [{"batch_id": para, "qty": 1}, {"batch_id": azi, "qty": 1}]
    r = sale(client, billing, lines, rx_ref="RX-7")
    assert r.status_code == 409 and r.json()["error"]["alerts"][0]["severity"] == "High"
    ack = [{"key": "rule:1", "reason": "Reviewed with prescriber"}]
    assert sale(client, billing, lines, rx_ref="RX-7", safety_acks=ack).status_code == 403  # billing role cannot review
    ok = sale(client, pharmacist, lines, rx_ref="RX-7", safety_acks=ack)
    assert ok.status_code == 201
    assert any(a.get("review", {}).get("reason") == "Reviewed with prescriber" for a in ok.json()["safety"])


def test_allergy_alert_is_critical(client, billing, pharmacist):
    cid = next(c["id"] for c in client.get("/api/customers", headers=billing).json() if c["allergies"])
    amox = batch_of(client, billing, "Amoxil-D 500 Capsule")["batch_id"]
    r = sale(client, billing, [{"batch_id": amox, "qty": 1}], customer_id=cid, rx_ref="RX-9")
    assert r.status_code == 409
    assert r.json()["error"]["alerts"][0]["type"] == "allergy" and r.json()["error"]["alerts"][0]["severity"] == "Critical"


def test_duplicate_ingredient_alert(client, billing):
    a = batch_of(client, billing, "Febrinil 650 Tablet")["batch_id"]
    b = batch_of(client, billing, "Calmex 650 Tablet")["batch_id"]
    r = client.post("/api/safety/check", headers=billing, json={"batch_ids": [a, b]}).json()
    assert any(x["type"] == "duplicate_ingredient" for x in r["alerts"])


# ---------- returns & accounting ----------
def test_return_restores_stock_and_books_refund(client, billing, pharmacist, owner):
    b = batch_of(client, billing, "Febrinil 650 Tablet")
    inv = sale(client, billing, [{"batch_id": b["batch_id"], "qty": 4}]).json()
    before = batch_of(client, billing, "Febrinil 650 Tablet")["qty"]
    assert client.post(f"/api/sales/{inv['id']}/returns", headers=billing, json={"items": [{"line_id": inv["lines"][0]["id"], "qty": 1}], "refund_mode": "cash", "reason": "wrong item"}).status_code == 403
    r = client.post(f"/api/sales/{inv['id']}/returns", headers=pharmacist, json={"items": [{"line_id": inv["lines"][0]["id"], "qty": 2}], "refund_mode": "cash", "reason": "wrong item"})
    assert r.status_code == 201 and r.json()["amount"] == "60.00"
    assert batch_of(client, billing, "Febrinil 650 Tablet")["qty"] == before + 2
    # cannot return more than was sold
    assert client.post(f"/api/sales/{inv['id']}/returns", headers=pharmacist, json={"items": [{"line_id": inv["lines"][0]["id"], "qty": 3}], "refund_mode": "cash", "reason": "again"}).status_code == 422
    rec = client.get("/api/finance/reconcile", headers=owner).json()
    assert rec["reconciled"] is True and D(rec["net_collection"]) == D("60.00")
    assert D(rec["cashbook_refunds"]) == D("-60.00")


def test_credit_sale_updates_receivable(client, billing, owner):
    cid = next(c["id"] for c in client.get("/api/customers", headers=billing).json() if not c["allergies"])
    b = batch_of(client, billing, "Febrinil 650 Tablet")["batch_id"]
    r = sale(client, billing, [{"batch_id": b, "qty": 2}], customer_id=cid, payment_mode="credit", paid="20")
    assert r.status_code == 201
    assert client.get("/api/dashboard", headers=owner).json()["customer_receivable"] == "40.00"
    assert sale(client, billing, [{"batch_id": b, "qty": 1}], payment_mode="credit").status_code == 422  # no customer


# ---------- stock ledger ----------
def test_adjust_count_transfer(client, owner, admin):
    tid = client.get("/api/admin/tenants", headers=admin).json()[0]["id"]
    client.post(f"/api/admin/tenants/{tid}/plan", headers=admin, json={"plan_code": "professional"})
    b = batch_of(client, owner, "Brufex 400 Tablet")
    assert client.post("/api/inventory/adjust", headers=owner, json={"batch_id": b["batch_id"], "qty_delta": -b["qty"] - 1, "reason": "too many"}).status_code == 409
    c = client.post("/api/inventory/count", headers=owner, json={"batch_id": b["batch_id"], "counted_qty": b["qty"] - 5}).json()
    assert c["difference"] == -5
    br = client.post("/api/branches", headers=owner, json={"name": "Second"})
    assert br.status_code == 402  # Professional plan allows one branch


def test_ledger_always_equals_inventory(client, owner, billing):
    b = batch_of(client, billing, "Febrinil 650 Tablet")
    sale(client, billing, [{"batch_id": b["batch_id"], "qty": 5}])
    led = client.get("/api/inventory/ledger", headers=owner, params={"batch_id": b["batch_id"], "limit": 1000}).json()
    assert sum(x["qty_delta"] for x in led) == batch_of(client, owner, "Febrinil 650 Tablet")["qty"]


# ---------- purchase ----------
def test_purchase_creates_batch_and_payable(client, owner):
    sup = client.get("/api/suppliers", headers=owner).json()[0]["id"]
    med = next(m for m in client.get("/api/medicines", headers=owner).json() if m["name"] == "Tempro 650 Tablet")
    body = {"supplier_id": sup, "invoice_no": "S-1", "invoice_date": dt.date.today().isoformat(),
            "lines": [{"medicine_id": med["id"], "batch_no": "T1", "expiry_date": (dt.date.today() + dt.timedelta(days=400)).isoformat(), "qty": 50, "rate": "12.00", "mrp": "20.00"}]}
    r = client.post("/api/purchases", headers=owner, json=body)
    assert r.status_code == 201 and r.json()["total"] == "600.00"
    assert client.post("/api/purchases", headers=owner, json=body).status_code == 409  # same supplier invoice twice
    assert batch_of(client, owner, "Tempro 650 Tablet")["qty"] == 50
    assert next(s for s in client.get("/api/suppliers", headers=owner).json() if s["id"] == sup)["outstanding"] == "600.00"
    assert client.post(f"/api/suppliers/{sup}/payments", headers=owner, json={"amount": "700"}).status_code == 422
    assert client.post(f"/api/suppliers/{sup}/payments", headers=owner, json={"amount": "250"}).json()["outstanding"] == "350.00"
    body["invoice_no"] = "S-2"; body["lines"][0]["expiry_date"] = (dt.date.today() - dt.timedelta(days=1)).isoformat()
    assert client.post("/api/purchases", headers=owner, json=body).status_code == 422  # expired goods refused


# ---------- import ----------
def test_import_validation_report_and_commit(client, owner):
    csv = ("name,brand,composition,dosage_form,manufacturer,mrp,barcode\n"
           "Newcin 250 Tablet,Newcin,Drugx 250 mg,tablet,Demo Labs Z,40,9200000000010\n"
           "Bad Row,,,tablet,,abc,\n"
           "Febrinil 650 Tablet,Febrinil,Paracetamol 650 mg,tablet,Demo Labs A,30,9100000000011\n")
    files = {"file": ("m.csv", io.BytesIO(csv.encode()), "text/csv")}
    rep = client.post("/api/import/medicines", headers=owner, files=files).json()
    assert rep["valid"] == 1 and len(rep["failed"]) == 1 and rep["failed"][0]["row"] == 3 and len(rep["duplicates"]) == 1 and rep["committed"] is False
    files = {"file": ("m.csv", io.BytesIO(csv.encode()), "text/csv")}
    rep = client.post("/api/import/medicines", headers=owner, params={"commit": True}, files=files).json()
    assert rep["created"] == 1
    m = next(x for x in client.get("/api/medicines", headers=owner).json() if x["name"] == "Newcin 250 Tablet")
    assert m["source"] == "import" and m["verified"] is False


def test_manual_medicine_duplicate_and_bad_composition(client, owner):
    base = {"name": "Febrinil 650 Tablet", "brand": "Febrinil", "composition": "Paracetamol 650 mg", "manufacturer": "Demo Labs A", "mrp": 30}
    assert client.post("/api/medicines", headers=owner, json=base).status_code == 409
    assert client.post("/api/medicines", headers=owner, json={**base, "name": "Z", "composition": "???"}).status_code == 422


# ---------- providers ----------
def test_provider_key_encrypted_and_never_returned(client, owner):
    r = client.post("/api/providers", headers=owner, json={"name": "example", "api_key": "super-secret-key"}).json()
    assert r["has_key"] is True and "super-secret-key" not in str(r)
    from app.db import SessionLocal
    from app.models import ProviderConfig
    with SessionLocal() as s:
        assert "super-secret-key" not in s.get(ProviderConfig, r["id"]).api_key_enc
    assert "super-secret-key" not in str(client.get("/api/providers", headers=owner).json())


def test_external_candidate_needs_manual_verification(client, owner):
    c = client.post("/api/providers/candidates", headers=owner, json={"provider": "x", "payload": {"name": "Extern 100", "composition": "Foo 100 mg", "mrp": 12}}).json()
    assert all(m["name"] != "Extern 100" for m in client.get("/api/medicines", headers=owner).json())
    m = client.post(f"/api/providers/candidates/{c['id']}/verify", headers=owner).json()
    assert m["source"] == "external" and m["verified"] is True


# ---------- SaaS admin ----------
def test_admin_onboarding_plans_metrics(client, admin):
    r = client.post("/api/admin/tenants", headers=admin, json={"name": "New Store", "owner_email": "n@new.local", "owner_name": "N", "owner_password": "Newstore@123!", "plan_code": "starter"})
    assert r.json()["status"] == "trial"
    client.patch("/api/admin/plans/starter", headers=admin, json={"price_inr_month": "1200"})
    assert next(p for p in client.get("/api/admin/plans", headers=admin).json() if p["code"] == "starter")["price_inr_month"] == "1200.00"
    m = client.get("/api/admin/metrics", headers=admin).json()
    assert m["tenants_total"] == 2 and m["by_status"]["active"] == 1


def test_dashboard_has_expected_sections(client, owner):
    d = client.get("/api/dashboard", headers=owner).json()
    for k in ["sales_today", "low_stock", "near_expiry", "expired_stock", "fast_moving", "slow_moving", "supplier_payable", "insights"]:
        assert k in d
    assert any(x["medicine"] == "Tempro 650 Tablet" for x in d["low_stock"])
