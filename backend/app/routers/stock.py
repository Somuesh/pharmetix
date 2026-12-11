import datetime as dt
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session
from ..db import get_db
from ..deps import require, branch_for, audit, feature
from ..models import Batch, Medicine, StockMovement, Supplier, PurchaseInvoice, PurchaseLine, PurchaseOrder, SupplierPayment, FinanceEntry, User
from ..services import ledger

router = APIRouter()
D = Decimal


@router.get("/inventory", tags=["inventory"])
def inventory(branch_id: int | None = None, u: User = Depends(require("inventory.read")), db: Session = Depends(get_db)):
    bid = branch_for(u, db, branch_id)
    batches = db.query(Batch).filter_by(tenant_id=u.tenant_id, branch_id=bid).all()
    sm = ledger.stock_map(db, u.tenant_id, bid)
    today = dt.date.today()
    out = []
    for b in sorted(batches, key=lambda b: (b.medicine.name, b.expiry_date)):
        q = sm.get(b.id, 0)
        status = "expired" if b.expiry_date < today else "near_expiry" if (b.expiry_date - today).days <= 90 else "ok"
        out.append({"batch_id": b.id, "medicine_id": b.medicine_id, "medicine": b.medicine.name, "batch_no": b.batch_no, "expiry": b.expiry_date.isoformat(),
                    "qty": q, "purchase_rate": str(b.purchase_rate), "mrp": str(b.mrp), "status": status, "value_at_cost": str(D(q) * b.purchase_rate)})
    return {"branch_id": bid, "batches": out, "stock_value_at_cost": str(sum((D(x["value_at_cost"]) for x in out), D(0)))}


@router.get("/inventory/ledger", tags=["inventory"])
def ledger_view(batch_id: int | None = None, medicine_id: int | None = None, limit: int = 200, branch_id: int | None = None,
                u: User = Depends(require("inventory.read")), db: Session = Depends(get_db)):
    bid = branch_for(u, db, branch_id)
    q = db.query(StockMovement).filter_by(tenant_id=u.tenant_id, branch_id=bid)
    if batch_id:
        q = q.filter_by(batch_id=batch_id)
    if medicine_id:
        q = q.filter_by(medicine_id=medicine_id)
    return [{"id": m.id, "at": m.at.isoformat(), "batch_id": m.batch_id, "medicine_id": m.medicine_id, "qty_delta": m.qty_delta, "reason": m.reason,
             "ref": f"{m.ref_type}:{m.ref_id}" if m.ref_type else "", "note": m.note} for m in q.order_by(StockMovement.id.desc()).limit(min(limit, 1000))]


class Adjust(BaseModel):
    batch_id: int
    qty_delta: int
    reason: str = Field(min_length=3)


@router.post("/inventory/adjust", tags=["inventory"])
def adjust(p: Adjust, u: User = Depends(require("inventory.write")), db: Session = Depends(get_db)):
    b = ledger.lock_batch(db, u.tenant_id, p.batch_id)
    branch_for(u, db, b.branch_id)
    ledger.move(db, tenant_id=u.tenant_id, batch=b, qty=p.qty_delta, reason="adjustment", note=p.reason, user_id=u.id)
    audit(db, u, "stock.adjust", "batch", b.id, f"{p.qty_delta}: {p.reason}")
    db.commit()
    return {"batch_id": b.id, "on_hand": ledger.on_hand(db, u.tenant_id, b.id)}


class Count(BaseModel):
    batch_id: int
    counted_qty: int = Field(ge=0)


@router.post("/inventory/count", tags=["inventory"])
def count(p: Count, u: User = Depends(require("inventory.write")), db: Session = Depends(get_db)):
    b = ledger.lock_batch(db, u.tenant_id, p.batch_id)
    branch_for(u, db, b.branch_id)
    diff = p.counted_qty - ledger.on_hand(db, u.tenant_id, b.id)
    if diff:
        ledger.move(db, tenant_id=u.tenant_id, batch=b, qty=diff, reason="count", note="physical count", user_id=u.id)
    audit(db, u, "stock.count", "batch", b.id, f"counted {p.counted_qty}, difference {diff}")
    db.commit()
    return {"batch_id": b.id, "difference": diff, "on_hand": p.counted_qty}


class Transfer(BaseModel):
    batch_id: int
    to_branch_id: int
    qty: int = Field(gt=0)


@router.post("/inventory/transfer", tags=["inventory"])
def transfer(p: Transfer, u: User = Depends(require("inventory.write")), db: Session = Depends(get_db)):
    src = ledger.lock_batch(db, u.tenant_id, p.batch_id)
    branch_for(u, db, src.branch_id)
    if p.to_branch_id == src.branch_id:
        raise HTTPException(422, "Choose a different branch")
    to_id = branch_for(User(tenant_id=u.tenant_id, branch_id=None, role=u.role), db, p.to_branch_id)  # must belong to this tenant
    dst = db.query(Batch).filter_by(tenant_id=u.tenant_id, branch_id=to_id, medicine_id=src.medicine_id, batch_no=src.batch_no).first()
    if not dst:
        dst = Batch(tenant_id=u.tenant_id, branch_id=to_id, medicine_id=src.medicine_id, batch_no=src.batch_no, mfg_date=src.mfg_date,
                    expiry_date=src.expiry_date, purchase_rate=src.purchase_rate, mrp=src.mrp, supplier_id=src.supplier_id)
        db.add(dst); db.flush()
    ledger.move(db, tenant_id=u.tenant_id, batch=src, qty=-p.qty, reason="transfer_out", ref_type="transfer", ref_id=to_id, user_id=u.id)
    ledger.move(db, tenant_id=u.tenant_id, batch=dst, qty=p.qty, reason="transfer_in", ref_type="transfer", ref_id=src.branch_id, user_id=u.id)
    audit(db, u, "stock.transfer", "batch", src.id, f"{p.qty} to branch {to_id}")
    db.commit()
    return {"from_batch": src.id, "to_batch": dst.id}


# ----- suppliers & purchases -----
class SupplierIn(BaseModel):
    name: str
    gstin: str = ""
    phone: str = ""


def outstanding(db: Session, tid: int, sid: int) -> Decimal:
    bought = db.query(func.coalesce(func.sum(PurchaseInvoice.total), 0)).filter_by(tenant_id=tid, supplier_id=sid).scalar()
    paid = db.query(func.coalesce(func.sum(SupplierPayment.amount), 0)).filter_by(tenant_id=tid, supplier_id=sid).scalar()
    return D(bought) - D(paid)


@router.post("/suppliers", tags=["purchase"], status_code=201)
def add_supplier(p: SupplierIn, u: User = Depends(require("supplier.write")), _f: User = Depends(feature("purchase")), db: Session = Depends(get_db)):
    s = Supplier(tenant_id=u.tenant_id, **p.model_dump())
    db.add(s); db.flush()
    audit(db, u, "supplier.create", "supplier", s.id, s.name)
    db.commit()
    return {"id": s.id, "name": s.name}


@router.get("/suppliers", tags=["purchase"])
def suppliers(u: User = Depends(require("purchase.read")), _f: User = Depends(feature("purchase")), db: Session = Depends(get_db)):
    return [{"id": s.id, "name": s.name, "gstin": s.gstin, "outstanding": str(outstanding(db, u.tenant_id, s.id))} for s in db.query(Supplier).filter_by(tenant_id=u.tenant_id)]


class PLine(BaseModel):
    medicine_id: int
    batch_no: str
    mfg_date: dt.date | None = None
    expiry_date: dt.date
    qty: int = Field(gt=0)
    rate: Decimal = Field(ge=0)
    mrp: Decimal = Field(gt=0)


class PurchaseIn(BaseModel):
    supplier_id: int
    invoice_no: str
    invoice_date: dt.date
    lines: list[PLine] = Field(min_length=1)
    branch_id: int | None = None
    po_id: int | None = None


@router.post("/purchases", tags=["purchase"], status_code=201)
def purchase(p: PurchaseIn, u: User = Depends(require("purchase.write")), _f: User = Depends(feature("purchase")), db: Session = Depends(get_db)):
    """Goods receipt: creates batches and ledger movements in one transaction."""
    bid = branch_for(u, db, p.branch_id)
    sup = db.get(Supplier, p.supplier_id)
    if not sup or sup.tenant_id != u.tenant_id:
        raise HTTPException(404, "Supplier not found")
    if db.query(PurchaseInvoice).filter_by(tenant_id=u.tenant_id, supplier_id=sup.id, invoice_no=p.invoice_no).first():
        raise HTTPException(409, "This supplier invoice number was already received")
    inv = PurchaseInvoice(tenant_id=u.tenant_id, branch_id=bid, supplier_id=sup.id, invoice_no=p.invoice_no, invoice_date=p.invoice_date, total=0)
    db.add(inv); db.flush()
    total = D(0)
    for l in p.lines:
        m = db.get(Medicine, l.medicine_id)
        if not m or m.tenant_id != u.tenant_id or m.archived:
            raise HTTPException(404, f"Medicine {l.medicine_id} not found")
        if l.expiry_date <= dt.date.today():
            raise HTTPException(422, f"Batch {l.batch_no} is already expired; do not receive it")
        b = db.query(Batch).filter_by(tenant_id=u.tenant_id, branch_id=bid, medicine_id=m.id, batch_no=l.batch_no).first()
        if b and b.expiry_date != l.expiry_date:
            raise HTTPException(409, f"Batch {l.batch_no} already exists with a different expiry date")
        if not b:
            b = Batch(tenant_id=u.tenant_id, branch_id=bid, medicine_id=m.id, batch_no=l.batch_no, mfg_date=l.mfg_date, expiry_date=l.expiry_date,
                      purchase_rate=l.rate, mrp=l.mrp, supplier_id=sup.id, purchase_ref=p.invoice_no)
            db.add(b); db.flush()
        ledger.move(db, tenant_id=u.tenant_id, batch=b, qty=l.qty, reason="purchase", ref_type="purchase", ref_id=inv.id, user_id=u.id)
        db.add(PurchaseLine(invoice_id=inv.id, medicine_id=m.id, batch_id=b.id, qty=l.qty, rate=l.rate, gst_pct=m.gst_pct))
        m.purchase_price = l.rate  # latest purchase price; full history is on the batches
        total += (l.rate * l.qty).quantize(D("0.01"))
    inv.total = total
    if p.po_id:
        po = db.get(PurchaseOrder, p.po_id)
        if not po or po.tenant_id != u.tenant_id or po.supplier_id != sup.id or po.status in ("cancelled", "received"):
            raise HTTPException(409, "Purchase order not found for this supplier, or already closed")
        for l in p.lines:
            pl = next((x for x in po.lines if x.medicine_id == l.medicine_id), None)
            if pl:
                pl.received_qty += l.qty
        po.status = "received" if all(x.received_qty >= x.qty for x in po.lines) else "partial"
    audit(db, u, "purchase.receive", "purchase_invoice", inv.id, f"{inv.invoice_no} {total}")
    db.commit()
    return {"id": inv.id, "total": str(total)}


class PReturn(BaseModel):
    batch_id: int
    qty: int = Field(gt=0)
    reason: str = Field(min_length=3)


@router.post("/purchase-returns", tags=["purchase"])
def purchase_return(p: PReturn, u: User = Depends(require("purchase.write")), _f: User = Depends(feature("purchase")), db: Session = Depends(get_db)):
    b = ledger.lock_batch(db, u.tenant_id, p.batch_id)
    branch_for(u, db, b.branch_id)
    if not b.supplier_id:
        raise HTTPException(422, "This batch has no supplier on record")
    ledger.move(db, tenant_id=u.tenant_id, batch=b, qty=-p.qty, reason="purchase_return", note=p.reason, user_id=u.id)
    credit = (b.purchase_rate * p.qty).quantize(D("0.01"))
    db.add(SupplierPayment(tenant_id=u.tenant_id, supplier_id=b.supplier_id, branch_id=b.branch_id, amount=credit, mode="return_credit"))
    audit(db, u, "purchase.return", "batch", b.id, f"{p.qty} units, credit {credit}")
    db.commit()
    return {"credit": str(credit)}


class Pay(BaseModel):
    amount: Decimal = Field(gt=0)
    mode: str = "bank"
    branch_id: int | None = None


@router.post("/suppliers/{sid}/payments", tags=["purchase"])
def pay_supplier(sid: int, p: Pay, u: User = Depends(require("purchase.write")), _f: User = Depends(feature("purchase")), db: Session = Depends(get_db)):
    s = db.get(Supplier, sid)
    if not s or s.tenant_id != u.tenant_id:
        raise HTTPException(404, "Supplier not found")
    if p.amount > outstanding(db, u.tenant_id, sid):
        raise HTTPException(422, "Payment is more than the outstanding amount")
    bid = branch_for(u, db, p.branch_id)
    sp = SupplierPayment(tenant_id=u.tenant_id, supplier_id=sid, branch_id=bid, amount=p.amount, mode=p.mode)
    db.add(sp); db.flush()
    db.add(FinanceEntry(tenant_id=u.tenant_id, branch_id=bid, kind="supplier_payment", mode=p.mode, amount=-p.amount, ref_type="supplier_payment", ref_id=sp.id))
    audit(db, u, "supplier.payment", "supplier", sid, str(p.amount))
    db.commit()
    return {"outstanding": str(outstanding(db, u.tenant_id, sid))}
