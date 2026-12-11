import datetime as dt
from conftest import *  # noqa


def _sup_med(client, h, name="Tempro 650 Tablet"):
    sup = client.get("/api/suppliers", headers=h).json()[0]["id"]
    med = next(m for m in client.get("/api/medicines", headers=h).json() if m["name"] == name)
    return sup, med["id"]


def _grn(sup, med, po, qty, inv):
    return {"supplier_id": sup, "invoice_no": inv, "invoice_date": dt.date.today().isoformat(), "po_id": po,
            "lines": [{"medicine_id": med, "batch_no": "G" + inv, "expiry_date": (dt.date.today() + dt.timedelta(days=400)).isoformat(), "qty": qty, "rate": "10.00", "mrp": "20.00"}]}


def test_po_lifecycle_partial_then_full_receive(client, owner):
    sup, med = _sup_med(client, owner)
    po = client.post("/api/purchase-orders", headers=owner, json={"supplier_id": sup, "lines": [{"medicine_id": med, "qty": 100, "rate": "10"}]})
    assert po.status_code == 201 and po.json()["status"] == "draft"
    pid = po.json()["id"]
    assert client.post(f"/api/purchase-orders/{pid}/status", headers=owner, json={"status": "sent"}).status_code == 200
    assert client.post("/api/purchases", headers=owner, json=_grn(sup, med, pid, 40, "A1")).status_code == 201
    assert client.get("/api/purchase-orders", headers=owner).json()[0]["status"] == "partial"
    assert client.post("/api/purchases", headers=owner, json=_grn(sup, med, pid, 60, "A2")).status_code == 201
    got = client.get("/api/purchase-orders", headers=owner).json()[0]
    assert got["status"] == "received" and got["lines"][0]["received_qty"] == 100
    # closed order cannot be received against again or cancelled
    assert client.post("/api/purchases", headers=owner, json=_grn(sup, med, pid, 1, "A3")).status_code == 409
    assert client.post(f"/api/purchase-orders/{pid}/status", headers=owner, json={"status": "cancelled"}).status_code == 409


def test_po_tenant_isolation_and_permissions(client, owner, billing):
    sup, med = _sup_med(client, owner)
    assert client.post("/api/purchase-orders", headers=billing, json={"supplier_id": sup, "lines": [{"medicine_id": med, "qty": 1}]}).status_code == 403
    assert client.post("/api/purchase-orders", headers=owner, json={"supplier_id": 99999, "lines": [{"medicine_id": med, "qty": 1}]}).status_code == 404
    assert client.post("/api/purchase-orders", headers=owner, json={"supplier_id": sup, "lines": [{"medicine_id": med, "qty": 0}]}).status_code == 422


def test_reorder_suggestions_rule_based(client, owner):
    r = client.get("/api/purchase/reorder-suggestions", headers=owner)
    assert r.status_code == 200 and "rule-based" in r.json()["basis"]
    for s in r.json()["suggestions"]:
        assert s["suggested_qty"] >= 1 and s["available"] <= s["reorder_level"]
