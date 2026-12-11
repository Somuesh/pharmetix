import datetime as dt, math
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session
from ..db import get_db
from ..deps import require, branch_for, audit, feature
from ..models import Batch, Medicine, PurchaseOrder, PurchaseOrderLine, SalesInvoice, SalesLine, Supplier, User
from ..services import ledger
from ..services.sales import next_number

router = APIRouter()
gate = feature("purchase")


class POLine(BaseModel):
    medicine_id: int
    qty: int = Field(gt=0)
    rate: Decimal = Field(default=Decimal(0), ge=0)


class POIn(BaseModel):
    supplier_id: int
    lines: list[POLine] = Field(min_length=1)
    note: str = ""
    branch_id: int | None = None


def po_dict(po: PurchaseOrder, names: dict):
    return {"id": po.id, "number": po.number, "supplier_id": po.supplier_id, "status": po.status, "note": po.note, "created_at": po.created_at.isoformat(),
            "lines": [{"medicine_id": l.medicine_id, "medicine": names.get(l.medicine_id, ""), "qty": l.qty, "rate": str(l.rate), "received_qty": l.received_qty} for l in po.lines]}


@router.post("/purchase-orders", tags=["purchase"], status_code=201)
def create_po(p: POIn, u: User = Depends(require("purchase.write")), _f: User = Depends(gate), db: Session = Depends(get_db)):
    bid = branch_for(u, db, p.branch_id)
    sup = db.get(Supplier, p.supplier_id)
    if not sup or sup.tenant_id != u.tenant_id:
        raise HTTPException(404, "Supplier not found")
    meds = {m.id: m for m in db.query(Medicine).filter(Medicine.tenant_id == u.tenant_id, Medicine.id.in_([l.medicine_id for l in p.lines]))}
    if len(meds) != len({l.medicine_id for l in p.lines}):
        raise HTTPException(404, "A medicine on the order was not found")
    po = PurchaseOrder(tenant_id=u.tenant_id, branch_id=bid, supplier_id=sup.id, number=next_number(db, u.tenant_id, bid, "po", "PO"), note=p.note)
    po.lines = [PurchaseOrderLine(medicine_id=l.medicine_id, qty=l.qty, rate=l.rate) for l in p.lines]
    db.add(po); db.flush()
    audit(db, u, "po.create", "purchase_order", po.id, po.number)
    db.commit()
    return po_dict(po, {k: m.name for k, m in meds.items()})


@router.get("/purchase-orders", tags=["purchase"])
def list_po(status: str | None = None, u: User = Depends(require("purchase.read")), _f: User = Depends(gate), db: Session = Depends(get_db)):
    q = db.query(PurchaseOrder).filter_by(tenant_id=u.tenant_id)
    if status:
        q = q.filter_by(status=status)
    names = {m.id: m.name for m in db.query(Medicine).filter_by(tenant_id=u.tenant_id)}
    return [po_dict(po, names) for po in q.order_by(PurchaseOrder.id.desc()).limit(100)]


class POStatus(BaseModel):
    status: str


@router.post("/purchase-orders/{pid}/status", tags=["purchase"])
def po_status(pid: int, p: POStatus, u: User = Depends(require("purchase.write")), _f: User = Depends(gate), db: Session = Depends(get_db)):
    po = db.get(PurchaseOrder, pid)
    if not po or po.tenant_id != u.tenant_id:
        raise HTTPException(404, "Purchase order not found")
    allowed = {"draft": {"sent", "cancelled"}, "sent": {"cancelled"}, "partial": {"cancelled"}}
    if p.status not in allowed.get(po.status, set()):
        raise HTTPException(409, f"Cannot change a {po.status} order to {p.status}")
    po.status = p.status
    audit(db, u, "po.status", "purchase_order", pid, p.status)
    db.commit()
    return {"id": po.id, "status": po.status}


@router.get("/purchase/reorder-suggestions", tags=["purchase"])
def reorder(branch_id: int | None = None, cover_days: int = 14, u: User = Depends(require("purchase.read")), _f: User = Depends(gate), db: Session = Depends(get_db)):
    """Rule-based: order enough to cover `cover_days` of 30-day sales velocity, and never less than the reorder level."""
    tid, bid = u.tenant_id, branch_for(u, db, branch_id)
    today = dt.date.today()
    sm = ledger.stock_map(db, tid, bid)
    avail: dict[int, int] = {}
    last_batch: dict[int, Batch] = {}
    for b in db.query(Batch).filter_by(tenant_id=tid, branch_id=bid).order_by(Batch.id):
        last_batch[b.medicine_id] = b
        if b.expiry_date >= today:
            avail[b.medicine_id] = avail.get(b.medicine_id, 0) + max(sm.get(b.id, 0), 0)
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=30)
    sold = dict(db.query(SalesLine.medicine_id, func.sum(SalesLine.qty - SalesLine.returned_qty)).join(SalesInvoice).filter(SalesInvoice.tenant_id == tid, SalesInvoice.branch_id == bid, SalesInvoice.created_at >= since).group_by(SalesLine.medicine_id).all())
    out = []
    for m in db.query(Medicine).filter_by(tenant_id=tid, archived=False):
        have, s30 = avail.get(m.id, 0), int(sold.get(m.id, 0) or 0)
        if have > m.reorder_level:
            continue
        target = max(m.reorder_level * 2, math.ceil(s30 / 30 * cover_days))
        lb = last_batch.get(m.id)
        out.append({"medicine_id": m.id, "medicine": m.name, "available": have, "reorder_level": m.reorder_level, "sold_30d": s30, "suggested_qty": max(target - have, 1),
                    "last_purchase_rate": str(lb.purchase_rate) if lb else None, "last_supplier_id": lb.supplier_id if lb else None})
    return {"basis": f"rule-based: cover {cover_days} days of 30-day sales, minimum 2x reorder level", "suggestions": sorted(out, key=lambda x: x["available"])}
