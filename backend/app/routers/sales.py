from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from ..db import get_db
from ..deps import require, branch_for, audit, REVIEW_ROLES
from ..models import Customer, Medicine, Batch, SalesInvoice, User
from ..services import sales as svc, safety

router = APIRouter()


class CustomerIn(BaseModel):
    name: str
    phone: str = ""
    address: str = ""
    allergies: list[str] = []


def cust_dict(c: Customer):
    return {"id": c.id, "name": c.name, "phone": c.phone, "address": c.address, "allergies": c.allergies, "balance": str(c.balance)}


@router.post("/customers", tags=["customers"], status_code=201)
def add_customer(p: CustomerIn, u: User = Depends(require("customer.write")), db: Session = Depends(get_db)):
    c = Customer(tenant_id=u.tenant_id, name=p.name, phone=p.phone, address=p.address, allergies=[a.strip().lower() for a in p.allergies if a.strip()])
    db.add(c); db.flush()
    audit(db, u, "customer.create", "customer", c.id, c.name)
    db.commit()
    return cust_dict(c)


@router.get("/customers", tags=["customers"])
def customers(u: User = Depends(require("customer.read")), db: Session = Depends(get_db)):
    return [cust_dict(c) for c in db.query(Customer).filter_by(tenant_id=u.tenant_id).order_by(Customer.name)]


class SafetyIn(BaseModel):
    batch_ids: list[int]
    customer_id: int | None = None


@router.post("/safety/check", tags=["safety"])
def safety_check(p: SafetyIn, u: User = Depends(require("sales.create")), db: Session = Depends(get_db)):
    batches = db.query(Batch).filter(Batch.tenant_id == u.tenant_id, Batch.id.in_(p.batch_ids or [0])).all()
    cust = db.get(Customer, p.customer_id) if p.customer_id else None
    if cust and cust.tenant_id != u.tenant_id:
        raise HTTPException(404, "Customer not found")
    alerts = safety.check(db, [b.medicine for b in batches], cust)
    return {"alerts": alerts, "needs_pharmacist_review": [a["key"] for a in alerts if a["severity"] in safety.NEEDS_REVIEW],
            "notice": "Demo ruleset. Absence of an alert does not mean a combination is safe."}


class SLine(BaseModel):
    batch_id: int
    qty: int = Field(gt=0)
    discount_pct: Decimal = Decimal(0)


class Ack(BaseModel):
    key: str
    reason: str = Field(min_length=3)


class SaleIn(BaseModel):
    lines: list[SLine]
    payment_mode: str = Field(pattern="^(cash|upi|card|wallet|credit|other)$")
    paid: Decimal | None = None
    customer_id: int | None = None
    rx_ref: str = ""
    client_ref: str | None = Field(default=None, max_length=60)
    safety_acks: list[Ack] = []
    branch_id: int | None = None


def inv_dict(i: SalesInvoice):
    return {"id": i.id, "number": i.number, "branch_id": i.branch_id, "customer_id": i.customer_id, "gross": str(i.gross), "discount": str(i.discount),
            "taxable": str(i.taxable), "gst": str(i.gst), "total": str(i.total), "paid": str(i.paid), "payment_mode": i.payment_mode, "rx_ref": i.rx_ref,
            "safety": i.safety, "created_at": i.created_at.isoformat(),
            "lines": [{"id": l.id, "medicine_id": l.medicine_id, "batch_id": l.batch_id, "qty": l.qty, "mrp": str(l.mrp), "discount_pct": str(l.discount_pct),
                       "gst_pct": str(l.gst_pct), "amount": str(l.amount), "returned_qty": l.returned_qty} for l in i.lines]}


@router.post("/sales", tags=["sales"], status_code=201)
def create_sale(p: SaleIn, u: User = Depends(require("sales.create")), db: Session = Depends(get_db)):
    bid = branch_for(u, db, p.branch_id)
    data = p.model_dump()
    data["lines"] = [l.model_dump() for l in p.lines]
    data["safety_acks"] = [a.model_dump() for a in p.safety_acks]
    try:
        inv, dup = svc.create_sale(db, u, bid, data)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {**inv_dict(inv), "duplicate_submission": dup}


@router.get("/sales", tags=["sales"])
def list_sales(limit: int = 50, branch_id: int | None = None, u: User = Depends(require("sales.create")), db: Session = Depends(get_db)):
    bid = branch_for(u, db, branch_id)
    return [inv_dict(i) for i in db.query(SalesInvoice).filter_by(tenant_id=u.tenant_id, branch_id=bid).order_by(SalesInvoice.id.desc()).limit(min(limit, 200))]


@router.get("/sales/{iid}", tags=["sales"])
def get_sale(iid: int, u: User = Depends(require("sales.create")), db: Session = Depends(get_db)):
    i = db.get(SalesInvoice, iid)
    if not i or i.tenant_id != u.tenant_id:
        raise HTTPException(404, "Invoice not found")
    return inv_dict(i)


class RLine(BaseModel):
    line_id: int
    qty: int = Field(gt=0)


class ReturnIn(BaseModel):
    items: list[RLine]
    refund_mode: str = Field(pattern="^(cash|upi|card|credit)$")
    reason: str = Field(min_length=3)


@router.post("/sales/{iid}/returns", tags=["sales"], status_code=201)
def return_sale(iid: int, p: ReturnIn, u: User = Depends(require("sales.return")), db: Session = Depends(get_db)):
    try:
        r = svc.create_return(db, u, iid, [x.model_dump() for x in p.items], p.refund_mode, p.reason)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return {"credit_note_no": r.credit_note_no, "amount": str(r.amount), "refund_mode": r.refund_mode}
