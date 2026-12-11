import datetime as dt
from decimal import Decimal, ROUND_HALF_UP
from fastapi import HTTPException
from sqlalchemy.orm import Session
from ..models import (Batch, Customer, FinanceEntry, Medicine, NumberSeries, SalesInvoice, SalesLine, SalesReturn, Tenant, User)
from ..deps import audit, REVIEW_ROLES
from . import ledger, safety

D = Decimal
def q2(x) -> Decimal:
    return D(x).quantize(D("0.01"), rounding=ROUND_HALF_UP)


def next_number(db: Session, tenant_id: int, branch_id: int, kind: str, prefix: str) -> str:
    s = db.query(NumberSeries).filter_by(tenant_id=tenant_id, branch_id=branch_id, kind=kind).with_for_update().first()
    if not s:
        s = NumberSeries(tenant_id=tenant_id, branch_id=branch_id, kind=kind, next_no=1)
        db.add(s)
        db.flush()
    n = s.next_no
    s.next_no += 1
    return f"{prefix}-{branch_id}-{dt.date.today().year % 100}-{n:05d}"


def price_line(mrp, qty, disc_pct, gst_pct, tax_mode):
    amount = q2(D(mrp) * qty * (1 - D(disc_pct) / 100))
    if tax_mode == "inclusive":
        taxable = q2(amount / (1 + D(gst_pct) / 100))
        gst = amount - taxable
        total = amount
    else:
        taxable = amount
        gst = q2(amount * D(gst_pct) / 100)
        total = amount + gst
    return amount, taxable, gst, total


def create_sale(db: Session, user: User, branch_id: int, p: dict) -> tuple[SalesInvoice, bool]:
    tid = user.tenant_id
    tenant = db.get(Tenant, tid)
    if p.get("client_ref"):
        ex = db.query(SalesInvoice).filter_by(tenant_id=tid, client_ref=p["client_ref"]).first()
        if ex:
            return ex, True  # duplicate submission (e.g. offline sync retry): return the original, create nothing
    if not p["lines"]:
        raise HTTPException(422, "A bill needs at least one line")
    cust = None
    if p.get("customer_id"):
        cust = db.get(Customer, p["customer_id"])
        if not cust or cust.tenant_id != tid:
            raise HTTPException(404, "Customer not found")
    ids = [l["batch_id"] for l in p["lines"]]
    if len(set(ids)) != len(ids):
        raise HTTPException(422, "Each batch may appear once per bill; increase the quantity instead")
    batches = {i: ledger.lock_batch(db, tid, i) for i in sorted(ids)}
    today = dt.date.today()
    lines, meds = [], []
    for l in p["lines"]:
        b = batches[l["batch_id"]]
        m: Medicine = b.medicine
        if b.branch_id != branch_id:
            raise HTTPException(403, f"Batch {b.batch_no} belongs to another branch")
        if m.archived:
            raise HTTPException(409, f"{m.name} is archived")
        if ledger.is_expired(b, today):
            raise HTTPException(409, f"Batch {b.batch_no} of {m.name} is expired and cannot be sold")
        if l["qty"] < 1:
            raise HTTPException(422, "Quantity must be at least 1")
        if ledger.on_hand(db, tid, b.id) < l["qty"]:
            raise HTTPException(409, f"Only {ledger.on_hand(db, tid, b.id)} in stock for batch {b.batch_no} of {m.name}")
        if D(l.get("discount_pct", 0)) > tenant.max_discount_pct or D(l.get("discount_pct", 0)) < 0:
            raise HTTPException(422, f"Discount must be between 0 and {tenant.max_discount_pct}%")
        if m.rx_class != "OTC" and not (p.get("rx_ref") or "").strip():
            raise HTTPException(422, f"{m.name} is prescription-only ({m.rx_class}); enter the prescription reference")
        meds.append(m)
        lines.append((l, b, m))
    # safety: serious alerts need a recorded pharmacist review
    alerts = safety.check(db, meds, cust)
    acks = {a["key"]: a for a in p.get("safety_acks", [])}
    reviewed = []
    for a in alerts:
        if a["severity"] in safety.NEEDS_REVIEW:
            ack = acks.get(a["key"])
            if not ack:
                raise HTTPException(409, {"message": "Safety alerts need pharmacist review", "alerts": alerts})
            if user.role not in REVIEW_ROLES:
                raise HTTPException(403, "Only a pharmacist or owner can review serious safety alerts")
            reviewed.append({**a, "review": {"by": user.id, "reason": ack.get("reason", ""), "at": dt.datetime.now(dt.timezone.utc).isoformat()}})
        else:
            reviewed.append(a)
    gross = disc_sum = taxable_sum = gst_sum = total = D(0)
    inv = SalesInvoice(tenant_id=tid, branch_id=branch_id, number=next_number(db, tid, branch_id, "sale", "INV"), client_ref=p.get("client_ref"),
                       customer_id=cust.id if cust else None, user_id=user.id, gross=0, discount=0, taxable=0, gst=0, total=0,
                       payment_mode=p["payment_mode"], paid=0, rx_ref=p.get("rx_ref", ""), safety=reviewed)
    for l, b, m in lines:
        amount, taxable, gst, lt = price_line(b.mrp, l["qty"], l.get("discount_pct", 0), m.gst_pct, tenant.tax_mode)
        gross += q2(b.mrp * l["qty"]); taxable_sum += taxable; gst_sum += gst; total += lt
        inv.lines.append(SalesLine(medicine_id=m.id, batch_id=b.id, qty=l["qty"], mrp=b.mrp, discount_pct=l.get("discount_pct", 0),
                                   gst_pct=m.gst_pct, amount=amount, cost=b.purchase_rate))
    inv.gross, inv.taxable, inv.gst, inv.total = gross, taxable_sum, gst_sum, q2(total)
    inv.discount = gross - sum((q2(b.mrp * l["qty"] * (1 - D(l.get("discount_pct", 0)) / 100)) for l, b, m in lines), D(0))
    mode = p["payment_mode"]
    if mode == "credit":
        if not cust:
            raise HTTPException(422, "Credit sales need a customer")
        paid = q2(p.get("paid") or 0)
    else:
        paid = inv.total
    if paid > inv.total:
        raise HTTPException(422, "Paid amount cannot exceed the total")
    inv.paid = paid
    db.add(inv)
    db.flush()
    for l, b, m in lines:
        ledger.move(db, tenant_id=tid, batch=b, qty=-l["qty"], reason="sale", ref_type="sale", ref_id=inv.id, user_id=user.id)
    if paid > 0:
        db.add(FinanceEntry(tenant_id=tid, branch_id=branch_id, kind="sale", mode=("cash" if mode == "credit" else mode), amount=paid, ref_type="sale", ref_id=inv.id))
    if cust and inv.total - paid > 0:
        cust.balance = D(cust.balance) + (inv.total - paid)
    audit(db, user, "sale.create", "sales_invoice", inv.id, f"{inv.number} total {inv.total}")
    return inv, False


def create_return(db: Session, user: User, invoice_id: int, items: list[dict], refund_mode: str, reason: str) -> SalesReturn:
    tid = user.tenant_id
    inv = db.get(SalesInvoice, invoice_id)
    if not inv or inv.tenant_id != tid:
        raise HTTPException(404, "Invoice not found")
    if user.branch_id and user.branch_id != inv.branch_id:
        raise HTTPException(403, "Invoice belongs to another branch")
    tenant = db.get(Tenant, tid)
    cust = db.get(Customer, inv.customer_id) if inv.customer_id else None
    if refund_mode == "credit" and not cust:
        raise HTTPException(422, "Store credit needs a customer on the invoice")
    by_id = {l.id: l for l in inv.lines}
    refund = D(0)
    for it in items:
        l = by_id.get(it["line_id"])
        if not l:
            raise HTTPException(404, f"Line {it['line_id']} is not on this invoice")
        if it["qty"] < 1 or it["qty"] > l.qty - l.returned_qty:
            raise HTTPException(422, f"Can return at most {l.qty - l.returned_qty} of this line")
        unit_total = (l.amount if tenant.tax_mode == "inclusive" else l.amount * (1 + D(l.gst_pct) / 100)) / l.qty
        refund += q2(unit_total * it["qty"])
        l.returned_qty += it["qty"]
        batch = ledger.lock_batch(db, tid, l.batch_id)
        ledger.move(db, tenant_id=tid, batch=batch, qty=it["qty"], reason="sale_return", ref_type="sale", ref_id=inv.id, note=reason, user_id=user.id)
    if not items:
        raise HTTPException(422, "Choose at least one line to return")
    ret = SalesReturn(tenant_id=tid, invoice_id=inv.id, credit_note_no=next_number(db, tid, inv.branch_id, "cn", "CN"), amount=refund, refund_mode=refund_mode, reason=reason)
    db.add(ret)
    db.flush()
    if refund_mode == "credit":
        cust.balance = D(cust.balance) - refund
    else:
        db.add(FinanceEntry(tenant_id=tid, branch_id=inv.branch_id, kind="sale_refund", mode=refund_mode, amount=-refund, ref_type="return", ref_id=ret.id))
    audit(db, user, "sale.return", "sales_return", ret.id, f"{ret.credit_note_no} {refund} against {inv.number}")
    return ret
