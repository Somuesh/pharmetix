import datetime as dt
from decimal import Decimal as D
from conftest import *  # noqa
from app.db import SessionLocal
from app.models import Tenant


def _tid(client, owner):
    return client.get("/api/auth/me", headers=owner).json()["tenant_id"]


def test_invoice_generate_pay_and_isolation(client, owner, admin, billing):
    tid = _tid(client, owner)
    r = client.post(f"/api/admin/tenants/{tid}/invoices", headers=admin, json={"months": 2})
    assert r.status_code == 201
    i = r.json()
    assert D(i["total"]) == D(i["amount"]) + D(i["gst"]) and i["status"] == "open"
    assert client.post(f"/api/admin/tenants/{tid}/invoices", headers=owner, json={}).status_code == 403
    nxt = client.post(f"/api/admin/tenants/{tid}/invoices", headers=admin, json={}).json()
    assert dt.date.fromisoformat(nxt["period_start"]) == dt.date.fromisoformat(i["period_end"]) + dt.timedelta(days=1)  # no overlap
    assert client.post(f"/api/admin/invoices/{i['id']}/pay", headers=admin, json={"payment_ref": "NEFT-1"}).status_code == 200
    assert client.post(f"/api/admin/invoices/{i['id']}/pay", headers=admin, json={"payment_ref": "again"}).status_code == 409
    assert client.post(f"/api/admin/invoices/{nxt['id']}/void", headers=admin).status_code == 200
    sub = client.get("/api/subscription", headers=owner).json()
    assert {x["number"] for x in sub["invoices"]} >= {i["number"]}
    assert client.get("/api/subscription", headers=billing).status_code == 403


def test_trial_expiry_locks_workspace_but_not_subscription(client, owner, admin):
    tid = _tid(client, owner)
    with SessionLocal() as db:
        t = db.get(Tenant, tid); old = (t.status, t.trial_ends)
        t.status, t.trial_ends = "trial", dt.date.today() - dt.timedelta(days=1); db.commit()
    try:
        assert client.get("/api/inventory", headers=owner).status_code == 402
        assert client.get("/api/subscription", headers=owner).status_code == 200
        assert client.post("/api/subscription/tickets", headers=owner, json={"subject": "Renew", "body": "Please renew"}).status_code == 201
        inv = client.post(f"/api/admin/tenants/{tid}/invoices", headers=admin, json={}).json()
        client.post(f"/api/admin/invoices/{inv['id']}/pay", headers=admin, json={"payment_ref": "UPI-9"})
        assert client.get("/api/inventory", headers=owner).status_code == 200  # paid -> active
    finally:
        with SessionLocal() as db:
            t = db.get(Tenant, tid); t.status, t.trial_ends = old; db.commit()


def test_suspension_and_tickets_and_admin_views(client, owner, admin):
    tid = _tid(client, owner)
    tk = client.post("/api/subscription/tickets", headers=owner, json={"subject": "Help", "body": "Need help"}).json()
    assert client.post(f"/api/admin/tickets/{tk['id']}/reply", headers=admin, json={"reply": "Done", "close": True}).status_code == 200
    mine = client.get("/api/subscription/tickets", headers=owner).json()
    assert next(x for x in mine if x["id"] == tk["id"])["status"] == "closed"
    assert client.get("/api/admin/tickets", headers=owner).status_code == 403
    assert client.get("/api/admin/api-usage", headers=admin).status_code == 200
    h = client.get("/api/admin/health", headers=admin).json()
    assert h["database"] == "ok"
    assert client.patch(f"/api/admin/tenants/{tid}/status", headers=admin, json={"status": "suspended"}).status_code == 200
    try:
        assert client.get("/api/inventory", headers=owner).status_code == 403
    finally:
        client.patch(f"/api/admin/tenants/{tid}/status", headers=admin, json={"status": "active"})
    assert client.get("/api/inventory", headers=owner).status_code == 200


def test_feature_flags_enforced_per_plan(client, owner, admin):
    tid = _tid(client, owner)
    client.post(f"/api/admin/tenants/{tid}/plan", headers=admin, json={"plan_code": "starter"})
    try:
        for url in ("/api/purchase-orders", "/api/accounting/pnl", "/api/providers"):
            assert client.get(url, headers=owner).status_code == 403, url
        assert client.get("/api/inventory", headers=owner).status_code == 200
    finally:
        client.post(f"/api/admin/tenants/{tid}/plan", headers=admin, json={"plan_code": "enterprise"})


def test_pharmacy_roles_can_never_reach_platform_admin_routes(client, owner, billing):
    from app.main import app
    paths = [(path, m.upper()) for path, ops in app.openapi()["paths"].items() if path.startswith("/api/admin") for m in ops]
    assert len(paths) >= 12
    for path, m in paths:
        url = path.replace("{tid}", "1").replace("{iid}", "1").replace("{code}", "starter")
        for h in (owner, billing):
            assert client.request(m, url, headers=h, json={}).status_code == 403, (m, path)


def test_bootstrap_creates_plans_and_admin_idempotently():
    from app.bootstrap import bootstrap
    from app.models import Plan, User
    import pytest
    with SessionLocal() as db:
        n_plans = db.query(Plan).count()
        r = bootstrap(db, "Root@Example.com", "a-long-password-1")
        assert db.query(Plan).count() >= 3 and db.query(User).filter_by(email="root@example.com", role="platform_admin").count() == 1
        assert bootstrap(db, "root@example.com", "a-long-password-1") == {"plans": 0, "admin": False}
        with pytest.raises(ValueError):
            bootstrap(db, "x@example.com", "short")
