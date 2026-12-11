import datetime as dt
from decimal import Decimal, ROUND_HALF_UP
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session
from ..db import get_db
from ..deps import require, branch_for, audit, feature
from ..models import Customer, Expense, FinanceEntry, PurchaseInvoice, PurchaseLine, SalesInvoice, SalesLine, Tenant, User
from .reports import day_bounds

router = APIRouter()
gate = feature("accounting")
D = Decimal
NOTE = "Management report computed from recorded transactions. It is NOT a GST return and is not filing-ready; have your CA verify before filing."


def q2(x):
    return D(x).quantize(D("0.01"), rounding=ROUND_HALF_UP)


def period(frm: dt.date | None, to: dt.date | None):
    to = to or dt.date.today()
    frm = frm or to.replace(day=1)
    if frm > to:
        raise HTTPException(422, "'from' must not be after 'to'")
    return frm, to, day_bounds(frm)[0], day_bounds(to)[1]


def sales_gst(db, tid, bid, a, b, inclusive):
    """Output GST by rate from invoice lines, net of returned quantities."""
    rows = db.query(SalesLine, SalesInvoice).join(SalesInvoice).filter(SalesInvoice.tenant_id == tid, SalesInvoice.branch_id == bid, SalesInvoice.created_at >= a, SalesInvoice.created_at < b).all()
    out: dict[str, dict] = {}
    cogs = D(0)
    for l, inv in rows:
        if l.qty == 0:
            continue
        net = D(l.amount) * (l.qty - l.returned_qty) / l.qty
        g = D(l.gst_pct)
        if inclusive:
            taxable = net / (1 + g / 100)
            tax = net - taxable
        else:
            taxable, tax = net, net * g / 100
        r = out.setdefault(str(g.normalize()), {"taxable": D(0), "gst": D(0)})
        r["taxable"] += taxable; r["gst"] += tax
        cogs += D(l.cost) * (l.qty - l.returned_qty)
    return out, cogs


def purchase_gst(db, tid, bid, a, b):
    rows = db.query(PurchaseLine, PurchaseInvoice).join(PurchaseInvoice, PurchaseLine.invoice_id == PurchaseInvoice.id).filter(PurchaseInvoice.tenant_id == tid, PurchaseInvoice.branch_id == bid, PurchaseInvoice.created_at >= a, PurchaseInvoice.created_at < b).all()
    out: dict[str, dict] = {}
    for l, _ in rows:
        t = D(l.rate) * l.qty
        r = out.setdefault(str(D(l.gst_pct).normalize()), {"taxable": D(0), "gst": D(0)})
        r["taxable"] += t; r["gst"] += t * D(l.gst_pct) / 100
    return out


def fmt(d):
    return {k: {"taxable": str(q2(v["taxable"])), "gst": str(q2(v["gst"]))} for k, v in sorted(d.items(), key=lambda x: D(x[0]))}


def tot(d, key):
    return q2(sum((v[key] for v in d.values()), D(0)))


@router.get("/accounting/gst", tags=["accounting"])
def gst_report(frm: dt.date | None = None, to: dt.date | None = None, branch_id: int | None = None, u: User = Depends(require("finance.read")), _f: User = Depends(gate), db: Session = Depends(get_db)):
    bid = branch_for(u, db, branch_id)
    f, t, a, b = period(frm, to)
    inclusive = db.get(Tenant, u.tenant_id).tax_mode == "inclusive"
    out, _ = sales_gst(db, u.tenant_id, bid, a, b, inclusive)
    inp = purchase_gst(db, u.tenant_id, bid, a, b)
    ot, it = tot(out, "gst"), tot(inp, "gst")
    return {"from": f.isoformat(), "to": t.isoformat(), "output_by_rate": fmt(out), "input_by_rate": fmt(inp),
            "output_gst": str(ot), "input_gst": str(it), "net_payable": str(ot - it), "note": NOTE}


@router.get("/accounting/pnl", tags=["accounting"])
def pnl(frm: dt.date | None = None, to: dt.date | None = None, branch_id: int | None = None, u: User = Depends(require("finance.read")), _f: User = Depends(gate), db: Session = Depends(get_db)):
    bid = branch_for(u, db, branch_id)
    f, t, a, b = period(frm, to)
    inclusive = db.get(Tenant, u.tenant_id).tax_mode == "inclusive"
    out, cogs = sales_gst(db, u.tenant_id, bid, a, b, inclusive)
    revenue = tot(out, "taxable")
    exp = db.query(Expense.category, func.sum(Expense.amount)).filter(Expense.tenant_id == u.tenant_id, Expense.branch_id == bid, Expense.on_date >= f, Expense.on_date <= t).group_by(Expense.category).all()
    exp_total = q2(sum((D(x[1]) for x in exp), D(0)))
    gp = revenue - q2(cogs)
    return {"from": f.isoformat(), "to": t.isoformat(), "revenue_ex_gst": str(revenue), "cogs": str(q2(cogs)), "gross_profit": str(gp),
            "expenses": {c: str(q2(v)) for c, v in exp}, "expenses_total": str(exp_total), "net_profit": str(gp - exp_total),
            "note": "COGS uses each batch's purchase rate at sale time, net of returns. " + NOTE}


class ExpenseIn(BaseModel):
    category: str = Field(min_length=1, max_length=40)
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    mode: str = Field(default="cash", pattern="^(cash|upi|card|bank)$")
    on_date: dt.date | None = None
    note: str = Field(default="", max_length=160)
    branch_id: int | None = None


@router.post("/expenses", tags=["accounting"], status_code=201)
def add_expense(p: ExpenseIn, u: User = Depends(require("finance.write")), _f: User = Depends(gate), db: Session = Depends(get_db)):
    bid = branch_for(u, db, p.branch_id)
    e = Expense(tenant_id=u.tenant_id, branch_id=bid, category=p.category.strip().lower(), amount=p.amount, mode=p.mode, on_date=p.on_date or dt.date.today(), note=p.note)
    db.add(e); db.flush()
    db.add(FinanceEntry(tenant_id=u.tenant_id, branch_id=bid, kind="expense", mode=p.mode, amount=-p.amount, ref_type="expense", ref_id=e.id))
    audit(db, u, "expense.create", "expense", e.id, f"{e.category} {e.amount}")
    db.commit()
    return {"id": e.id, "category": e.category, "amount": str(e.amount), "mode": e.mode, "on_date": e.on_date.isoformat()}


@router.get("/expenses", tags=["accounting"])
def list_expenses(frm: dt.date | None = None, to: dt.date | None = None, branch_id: int | None = None, u: User = Depends(require("finance.read")), _f: User = Depends(gate), db: Session = Depends(get_db)):
    bid = branch_for(u, db, branch_id)
    f, t, _, _ = period(frm, to)
    rows = db.query(Expense).filter(Expense.tenant_id == u.tenant_id, Expense.branch_id == bid, Expense.on_date >= f, Expense.on_date <= t).order_by(Expense.on_date.desc(), Expense.id.desc())
    return [{"id": e.id, "category": e.category, "amount": str(e.amount), "mode": e.mode, "on_date": e.on_date.isoformat(), "note": e.note} for e in rows]


@router.get("/accounting/daybook", tags=["accounting"])
def daybook(day: dt.date | None = None, branch_id: int | None = None, u: User = Depends(require("finance.read")), _f: User = Depends(gate), db: Session = Depends(get_db)):
    bid = branch_for(u, db, branch_id)
    day = day or dt.date.today()
    a, b = day_bounds(day)
    rows = db.query(FinanceEntry).filter(FinanceEntry.tenant_id == u.tenant_id, FinanceEntry.branch_id == bid, FinanceEntry.at >= a, FinanceEntry.at < b).order_by(FinanceEntry.id).all()
    by_mode: dict[str, D] = {}
    for r in rows:
        by_mode[r.mode or "other"] = by_mode.get(r.mode or "other", D(0)) + D(r.amount)
    return {"date": day.isoformat(), "entries": [{"id": r.id, "kind": r.kind, "mode": r.mode, "amount": str(r.amount), "ref_type": r.ref_type, "ref_id": r.ref_id} for r in rows],
            "net_by_mode": {k: str(q2(v)) for k, v in by_mode.items()}, "net_total": str(q2(sum(by_mode.values(), D(0))))}


class ReceiptIn(BaseModel):
    amount: Decimal = Field(gt=0, max_digits=12, decimal_places=2)
    mode: str = Field(default="cash", pattern="^(cash|upi|card|bank)$")
    branch_id: int | None = None


@router.post("/customers/{cid}/payments", tags=["accounting"], status_code=201)
def customer_payment(cid: int, p: ReceiptIn, u: User = Depends(require("customer.write")), db: Session = Depends(get_db)):
    """Collect an outstanding credit-sale balance. Not allowed to exceed what the customer owes."""
    bid = branch_for(u, db, p.branch_id)
    c = db.query(Customer).filter_by(id=cid, tenant_id=u.tenant_id).with_for_update().first()
    if not c:
        raise HTTPException(404, "Customer not found")
    if p.amount > D(c.balance):
        raise HTTPException(422, f"Payment exceeds the outstanding balance of {c.balance}")
    c.balance = D(c.balance) - p.amount
    db.add(FinanceEntry(tenant_id=u.tenant_id, branch_id=bid, kind="customer_receipt", mode=p.mode, amount=p.amount, ref_type="customer", ref_id=c.id))
    audit(db, u, "customer.payment", "customer", c.id, str(p.amount))
    db.commit()
    return {"customer_id": c.id, "balance": str(c.balance)}
