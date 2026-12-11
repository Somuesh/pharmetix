import datetime as dt
from decimal import Decimal
from fastapi import APIRouter, Depends
from sqlalchemy import func
from sqlalchemy.orm import Session
from ..db import get_db
from ..deps import require, branch_for
from ..models import (Tenant, Batch, Customer, FinanceEntry, Medicine, PurchaseInvoice, SalesInvoice, SalesLine, StockMovement, User, Supplier)
from ..services import ledger
from .stock import outstanding

router = APIRouter()
D = Decimal


def day_bounds(d: dt.date):
    a = dt.datetime.combine(d, dt.time.min, tzinfo=dt.timezone.utc)
    return a, a + dt.timedelta(days=1)


@router.get("/dashboard", tags=["reports"])
def dashboard(branch_id: int | None = None, u: User = Depends(require("dashboard.read")), db: Session = Depends(get_db)):
    tid = u.tenant_id
    bid = branch_for(u, db, branch_id)
    today = dt.date.today()
    a, b = day_bounds(today)
    inv = db.query(SalesInvoice).filter(SalesInvoice.tenant_id == tid, SalesInvoice.branch_id == bid, SalesInvoice.created_at >= a, SalesInvoice.created_at < b).all()
    sales = sum((i.total for i in inv), D(0))
    profit = D(0)
    inclusive = db.get(Tenant, tid).tax_mode == "inclusive"
    for i in inv:
        for l in i.lines:
            rev = l.amount / (1 + D(l.gst_pct) / 100) if inclusive else l.amount  # revenue excluding GST
            profit += (rev / l.qty - l.cost) * (l.qty - l.returned_qty)
    purchases = db.query(func.coalesce(func.sum(PurchaseInvoice.total), 0)).filter(PurchaseInvoice.tenant_id == tid, PurchaseInvoice.branch_id == bid, PurchaseInvoice.created_at >= a, PurchaseInvoice.created_at < b).scalar()
    coll = {}
    for mode, amt in db.query(FinanceEntry.mode, func.sum(FinanceEntry.amount)).filter(FinanceEntry.tenant_id == tid, FinanceEntry.branch_id == bid, FinanceEntry.at >= a, FinanceEntry.at < b, FinanceEntry.kind.in_(["sale", "sale_refund"])).group_by(FinanceEntry.mode):
        coll[mode] = str(amt)
    sm = ledger.stock_map(db, tid, bid)
    batches = db.query(Batch).filter_by(tenant_id=tid, branch_id=bid).all()
    per_med: dict[int, int] = {}
    near, expired = [], []
    for bt in batches:
        q = sm.get(bt.id, 0)
        if q <= 0:
            continue
        row = {"medicine": bt.medicine.name, "batch_no": bt.batch_no, "qty": q, "expiry": bt.expiry_date.isoformat()}
        if bt.expiry_date < today:
            expired.append(row)
        else:
            per_med[bt.medicine_id] = per_med.get(bt.medicine_id, 0) + q
            if (bt.expiry_date - today).days <= 90:
                near.append(row)
    low = []
    for m in db.query(Medicine).filter_by(tenant_id=tid, archived=False):
        if per_med.get(m.id, 0) <= m.reorder_level:
            low.append({"medicine": m.name, "available": per_med.get(m.id, 0), "reorder_level": m.reorder_level})
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=30)
    sold = dict(db.query(SalesLine.medicine_id, func.sum(SalesLine.qty - SalesLine.returned_qty)).join(SalesInvoice).filter(SalesInvoice.tenant_id == tid, SalesInvoice.branch_id == bid, SalesInvoice.created_at >= since).group_by(SalesLine.medicine_id).all())
    names = {m.id: m.name for m in db.query(Medicine).filter_by(tenant_id=tid)}
    fast = sorted(({"medicine": names[k], "sold_30d": int(v)} for k, v in sold.items()), key=lambda x: -x["sold_30d"])[:5]
    slow = sorted(({"medicine": names[mid], "sold_30d": int(sold.get(mid, 0)), "on_hand": q} for mid, q in per_med.items() if sold.get(mid, 0) == 0), key=lambda x: -x["on_hand"])[:5]
    receivable = db.query(func.coalesce(func.sum(Customer.balance), 0)).filter(Customer.tenant_id == tid, Customer.balance > 0).scalar()
    payable = sum((outstanding(db, tid, s.id) for s in db.query(Supplier).filter_by(tenant_id=tid)), D(0))
    recent = [{"number": i.number, "total": str(i.total), "mode": i.payment_mode, "at": i.created_at.isoformat()} for i in db.query(SalesInvoice).filter_by(tenant_id=tid, branch_id=bid).order_by(SalesInvoice.id.desc()).limit(8)]
    insights = []
    if expired:
        insights.append(f"{len(expired)} batch(es) are expired and still hold stock. Quarantine them and raise a purchase return where possible.")
    if near:
        insights.append(f"{len(near)} batch(es) expire within 90 days. Consider discounting or returning them to the supplier.")
    if low:
        insights.append(f"{len(low)} product(s) are at or below their reorder level.")
    if slow:
        insights.append(f"{slow[0]['medicine']} has {slow[0]['on_hand']} units and no sales in 30 days.")
    return {"branch_id": bid, "date": today.isoformat(), "sales_today": str(sales), "invoices_today": len(inv), "purchases_today": str(purchases),
            "gross_profit_today": str(D(profit).quantize(D("0.01"))), "collection_today": coll, "low_stock": low, "near_expiry": near, "expired_stock": expired,
            "fast_moving": fast, "slow_moving": slow, "customer_receivable": str(receivable), "supplier_payable": str(payable), "recent": recent,
            "insights": insights, "insights_note": "Rule-based insights computed from your data (no AI model involved)."}


@router.get("/finance/reconcile", tags=["reports"])
def reconcile(branch_id: int | None = None, u: User = Depends(require("finance.read")), db: Session = Depends(get_db)):
    """Proves the books tie out: cashbook sale entries = paid on invoices - refunds."""
    tid = u.tenant_id
    bid = branch_for(u, db, branch_id)
    invoices_paid = db.query(func.coalesce(func.sum(SalesInvoice.paid), 0)).filter_by(tenant_id=tid, branch_id=bid).scalar()
    sale_entries = db.query(func.coalesce(func.sum(FinanceEntry.amount), 0)).filter_by(tenant_id=tid, branch_id=bid, kind="sale").scalar()
    refunds = db.query(func.coalesce(func.sum(FinanceEntry.amount), 0)).filter_by(tenant_id=tid, branch_id=bid, kind="sale_refund").scalar()
    ledger_net = db.query(func.coalesce(func.sum(StockMovement.qty_delta), 0)).filter_by(tenant_id=tid, branch_id=bid).scalar()
    return {"invoices_paid": str(invoices_paid), "cashbook_sales": str(sale_entries), "cashbook_refunds": str(refunds),
            "net_collection": str(D(sale_entries) + D(refunds)), "reconciled": D(invoices_paid) == D(sale_entries), "ledger_net_units": int(ledger_net)}
