import datetime as dt, os
from decimal import Decimal, ROUND_HALF_UP
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, text
from sqlalchemy.orm import Session
from ..db import get_db
from ..deps import require, audit
from ..models import AuditEvent, Branch, Plan, ProviderLog, SubscriptionInvoice, SupportTicket, Tenant, User, utcnow

router = APIRouter()
D = Decimal
# Platform GST on the SaaS fee. Configurable; 18% is the common rate for software services but must be confirmed by your CA.
SAAS_GST_PCT = D(os.getenv("SAAS_GST_PCT", "18"))


def inv_dict(i: SubscriptionInvoice):
    return {"id": i.id, "tenant_id": i.tenant_id, "number": i.number, "plan": i.plan_code, "period_start": i.period_start.isoformat(), "period_end": i.period_end.isoformat(),
            "amount": str(i.amount), "gst": str(i.gst), "total": str(i.total), "status": i.status, "paid_at": i.paid_at.isoformat() if i.paid_at else None, "payment_ref": i.payment_ref}


# ---------- tenant side (exempt from trial-expiry lock so an expired tenant can see and settle invoices) ----------
@router.get("/subscription", tags=["subscription"])
def my_subscription(u: User = Depends(require("subscription.read")), db: Session = Depends(get_db)):
    t = db.get(Tenant, u.tenant_id)
    today = dt.date.today()
    days_left = (t.trial_ends - today).days if t.status == "trial" and t.trial_ends else None
    invs = db.query(SubscriptionInvoice).filter_by(tenant_id=t.id).order_by(SubscriptionInvoice.id.desc()).limit(24).all()
    return {"plan": {"code": t.plan.code, "name": t.plan.name, "price_inr_month": str(t.plan.price_inr_month), "max_branches": t.plan.max_branches, "features": t.plan.features},
            "status": t.status, "trial_ends": t.trial_ends.isoformat() if t.trial_ends else None, "trial_days_left": days_left,
            "usage": {"branches": db.query(Branch).filter_by(tenant_id=t.id, active=True).count(), "users": db.query(User).filter_by(tenant_id=t.id).count()},
            "invoices": [inv_dict(i) for i in invs], "payment_note": "Payments are recorded by the platform team after you pay them; no online payment gateway is connected."}


class TicketIn(BaseModel):
    subject: str = Field(min_length=3, max_length=160)
    body: str = Field(min_length=3, max_length=4000)


@router.post("/subscription/tickets", tags=["subscription"], status_code=201)
def open_ticket(p: TicketIn, u: User = Depends(require("subscription.read")), db: Session = Depends(get_db)):
    t = SupportTicket(tenant_id=u.tenant_id, user_id=u.id, subject=p.subject, body=p.body)
    db.add(t); db.flush(); audit(db, u, "ticket.open", "ticket", t.id, p.subject); db.commit()
    return {"id": t.id, "status": t.status}


@router.get("/subscription/tickets", tags=["subscription"])
def my_tickets(u: User = Depends(require("subscription.read")), db: Session = Depends(get_db)):
    return [{"id": t.id, "subject": t.subject, "status": t.status, "reply": t.reply, "created_at": t.created_at.isoformat()} for t in db.query(SupportTicket).filter_by(tenant_id=u.tenant_id).order_by(SupportTicket.id.desc())]


# ---------- platform admin ----------
class GenInvoice(BaseModel):
    months: int = Field(default=1, ge=1, le=24)


@router.post("/admin/tenants/{tid}/invoices", tags=["platform"], status_code=201)
def generate_invoice(tid: int, p: GenInvoice, u: User = Depends(require("platform.admin")), db: Session = Depends(get_db)):
    t = db.get(Tenant, tid)
    if not t:
        raise HTTPException(404, "Tenant not found")
    last = db.query(func.max(SubscriptionInvoice.period_end)).filter_by(tenant_id=tid).scalar()
    start = (last + dt.timedelta(days=1)) if last else dt.date.today()
    end = start + dt.timedelta(days=30 * p.months - 1)
    amount = (t.plan.price_inr_month * p.months).quantize(D("0.01"), rounding=ROUND_HALF_UP)
    gst = (amount * SAAS_GST_PCT / 100).quantize(D("0.01"), rounding=ROUND_HALF_UP)
    n = db.query(func.count(SubscriptionInvoice.id)).scalar() + 1
    inv = SubscriptionInvoice(tenant_id=tid, number=f"SUB-{dt.date.today().year % 100}-{n:05d}", plan_code=t.plan.code, period_start=start, period_end=end, amount=amount, gst=gst, total=amount + gst)
    db.add(inv); db.flush(); audit(db, u, "subinvoice.create", "tenant", tid, inv.number); db.commit()
    return inv_dict(inv)


@router.get("/admin/invoices", tags=["platform"])
def all_invoices(status: str | None = None, u: User = Depends(require("platform.admin")), db: Session = Depends(get_db)):
    q = db.query(SubscriptionInvoice)
    if status:
        q = q.filter_by(status=status)
    return [inv_dict(i) for i in q.order_by(SubscriptionInvoice.id.desc()).limit(200)]


class PayIn(BaseModel):
    payment_ref: str = Field(min_length=1, max_length=80)


@router.post("/admin/invoices/{iid}/pay", tags=["platform"])
def mark_paid(iid: int, p: PayIn, u: User = Depends(require("platform.admin")), db: Session = Depends(get_db)):
    i = db.get(SubscriptionInvoice, iid)
    if not i:
        raise HTTPException(404, "Invoice not found")
    if i.status != "open":
        raise HTTPException(409, f"Invoice is already {i.status}")
    i.status, i.paid_at, i.payment_ref = "paid", utcnow(), p.payment_ref
    t = db.get(Tenant, i.tenant_id)
    if t.status == "trial":
        t.status, t.trial_ends = "active", None
    audit(db, u, "subinvoice.paid", "tenant", i.tenant_id, f"{i.number} ref {p.payment_ref}")
    db.commit()
    return inv_dict(i)


@router.post("/admin/invoices/{iid}/void", tags=["platform"])
def void_invoice(iid: int, u: User = Depends(require("platform.admin")), db: Session = Depends(get_db)):
    i = db.get(SubscriptionInvoice, iid)
    if not i or i.status != "open":
        raise HTTPException(409, "Only an open invoice can be voided")
    i.status = "void"; audit(db, u, "subinvoice.void", "tenant", i.tenant_id, i.number); db.commit()
    return inv_dict(i)


@router.get("/admin/tickets", tags=["platform"])
def all_tickets(u: User = Depends(require("platform.admin")), db: Session = Depends(get_db)):
    names = {t.id: t.name for t in db.query(Tenant)}
    return [{"id": t.id, "tenant": names.get(t.tenant_id), "subject": t.subject, "body": t.body, "status": t.status, "reply": t.reply} for t in db.query(SupportTicket).order_by(SupportTicket.id.desc()).limit(200)]


class ReplyIn(BaseModel):
    reply: str = Field(min_length=1, max_length=4000)
    close: bool = False


@router.post("/admin/tickets/{tid}/reply", tags=["platform"])
def reply_ticket(tid: int, p: ReplyIn, u: User = Depends(require("platform.admin")), db: Session = Depends(get_db)):
    t = db.get(SupportTicket, tid)
    if not t:
        raise HTTPException(404, "Ticket not found")
    t.reply, t.status = p.reply, ("closed" if p.close else "answered")
    audit(db, u, "ticket.reply", "ticket", tid); db.commit()
    return {"id": t.id, "status": t.status}


@router.get("/admin/api-usage", tags=["platform"])
def api_usage(days: int = 7, u: User = Depends(require("platform.admin")), db: Session = Depends(get_db)):
    """External medicine-provider call volume per tenant, from the request log (no keys or bodies are stored there)."""
    since = utcnow() - dt.timedelta(days=days)
    rows = db.query(ProviderLog.tenant_id, ProviderLog.outcome, func.count()).filter(ProviderLog.at >= since).group_by(ProviderLog.tenant_id, ProviderLog.outcome).all()
    names = {t.id: t.name for t in db.query(Tenant)}
    out: dict[int, dict] = {}
    for tid, outcome, n in rows:
        out.setdefault(tid, {"tenant": names.get(tid), "calls": {}})["calls"][outcome] = n
    return {"days": days, "tenants": [{"tenant_id": k, **v} for k, v in out.items()]}


@router.get("/admin/health", tags=["platform"])
def system_health(u: User = Depends(require("platform.admin")), db: Session = Depends(get_db)):
    try:
        db.execute(text("select 1")); dbok = True
    except Exception:
        dbok = False
    since = utcnow() - dt.timedelta(days=1)
    return {"database": "ok" if dbok else "down", "tenants": db.query(Tenant).count(), "users": db.query(User).count(),
            "audit_events_24h": db.query(AuditEvent).filter(AuditEvent.at >= since).count(),
            "open_tickets": db.query(SupportTicket).filter(SupportTicket.status == "open").count(),
            "open_invoices": db.query(SubscriptionInvoice).filter_by(status="open").count(),
            "providers_circuit_open": db.query(ProviderLog).filter(ProviderLog.outcome == "circuit_open", ProviderLog.at >= since).count()}
