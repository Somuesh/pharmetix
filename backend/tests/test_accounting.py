import datetime as dt
from decimal import Decimal as D
from conftest import *  # noqa
from test_core import sale


def test_gst_report_ties_to_invoices_and_input_gst(client, owner, billing):
    b = batch_of(client, billing, "Febrinil 650 Tablet")
    inv = sale(client, billing, [{"batch_id": b["batch_id"], "qty": 4}]).json()
    # purchase brings input GST
    sup = client.get("/api/suppliers", headers=owner).json()[0]["id"]
    med = next(m for m in client.get("/api/medicines", headers=owner).json() if m["name"] == "Tempro 650 Tablet")
    r = client.post("/api/purchases", headers=owner, json={"supplier_id": sup, "invoice_no": "GST-1", "invoice_date": dt.date.today().isoformat(),
        "lines": [{"medicine_id": med["id"], "batch_no": "GX", "expiry_date": (dt.date.today() + dt.timedelta(days=300)).isoformat(), "qty": 100, "rate": "10.00", "mrp": "20.00"}]})
    assert r.status_code == 201
    g = client.get("/api/accounting/gst", headers=owner).json()
    assert abs(D(g["output_gst"]) - D(inv["gst"])) <= D("0.02")
    assert sum(D(v["gst"]) for v in g["input_by_rate"].values()) == D(g["input_gst"])
    assert D(g["input_gst"]) > 0 and "NOT a GST return" in g["note"]
    assert D(g["net_payable"]) == D(g["output_gst"]) - D(g["input_gst"])


def test_gst_report_net_of_returns(client, owner, billing, pharmacist):
    b = batch_of(client, billing, "Febrinil 650 Tablet")
    inv = sale(client, billing, [{"batch_id": b["batch_id"], "qty": 4}]).json()
    before = D(client.get("/api/accounting/gst", headers=owner).json()["output_gst"])
    rr = client.post(f"/api/sales/{inv['id']}/returns", headers=pharmacist, json={"items": [{"line_id": inv["lines"][0]["id"], "qty": 4}], "refund_mode": "cash", "reason": "test"})
    assert rr.status_code == 201, rr.text
    after = D(client.get("/api/accounting/gst", headers=owner).json()["output_gst"])
    assert before - after == D(inv["gst"]) or abs((before - after) - D(inv["gst"])) <= D("0.02")


def test_expense_pnl_and_daybook(client, owner):
    p0 = client.get("/api/accounting/pnl", headers=owner).json()
    assert client.post("/api/expenses", headers=owner, json={"category": "Rent", "amount": "500.00", "mode": "bank"}).status_code == 201
    assert client.post("/api/expenses", headers=owner, json={"category": "x", "amount": "-1"}).status_code == 422
    p1 = client.get("/api/accounting/pnl", headers=owner).json()
    assert D(p1["expenses_total"]) - D(p0["expenses_total"]) == D("500.00")
    assert D(p1["net_profit"]) == D(p1["gross_profit"]) - D(p1["expenses_total"])
    day = client.get("/api/accounting/daybook", headers=owner).json()
    assert any(e["kind"] == "expense" for e in day["entries"]) and "bank" in day["net_by_mode"]


def test_customer_payment_clears_receivable(client, billing, owner):
    cid = client.post("/api/customers", headers=owner, json={"name": "Credit Cust"}).json()["id"]
    b = batch_of(client, billing, "Febrinil 650 Tablet")["batch_id"]
    assert sale(client, billing, [{"batch_id": b, "qty": 2}], customer_id=cid, payment_mode="credit", paid="0").status_code == 201
    bal = D(next(c for c in client.get("/api/customers", headers=owner).json() if c["id"] == cid)["balance"])
    assert bal > 0
    assert client.post(f"/api/customers/{cid}/payments", headers=owner, json={"amount": str(bal + 1)}).status_code == 422
    r = client.post(f"/api/customers/{cid}/payments", headers=owner, json={"amount": str(bal), "mode": "upi"})
    assert r.status_code == 201 and D(r.json()["balance"]) == 0


def test_accounting_permissions_and_plan_gate(client, billing, owner, admin):
    assert client.get("/api/accounting/gst", headers=billing).status_code == 403
    assert client.post("/api/expenses", headers=billing, json={"category": "a", "amount": "1"}).status_code == 403
    tid = client.get("/api/auth/me", headers=owner).json()["tenant_id"]
    assert client.post(f"/api/admin/tenants/{tid}/plan", headers=admin, json={"plan_code": "starter"}).status_code == 200
    try:
        assert client.get("/api/accounting/gst", headers=owner).status_code == 403
    finally:
        client.post(f"/api/admin/tenants/{tid}/plan", headers=admin, json={"plan_code": "enterprise"})
