"""Pharmacy assistant: deterministic intent routing onto the store's own data.

No language model is involved: every answer is produced by a query over this tenant's records, and each reply names its data source.
Clinical equivalence only ever comes from the composition key (alternatives service). Free-text questions that match no intent get a menu of
supported questions, never a guess."""
import datetime as dt, re
from decimal import Decimal
from sqlalchemy import func
from sqlalchemy.orm import Session
from ..deps import has
from ..models import Batch, Medicine, SalesInvoice, SalesLine, User
from . import alternatives as alt
from .ledger import stock_map

D = Decimal
STOP = set("""a an the of for in on is are do we have there any what which how much many show me tell about please my our store stock and or to with
price prices cost info information details detail composition ingredients contain contains available availability cheaper cheapest cheap substitute substitutes alternative
alternatives generic equivalent same brand brands medicine tablet tablets can i get give list find check""".split())

MENU = ["Which medicines are expiring in 30 days?", "What is running low?", "Top selling medicines this month", "How are sales today?",
        "Cheaper alternative for <medicine>", "Do we have <medicine> in stock?", "Composition of <medicine>", "What should I reorder?"]


def _med(db, tid, q):
    words = [w for w in re.findall(r"[a-z0-9][a-z0-9+\-\.]*", q.lower()) if w not in STOP]
    if not words:
        return None, []
    hits = alt.fuzzy_find(db, tid, " ".join(words), limit=3)
    if hits and hits[0][0] >= 0.6:
        return hits[0][1], hits
    return None, hits


def _expiring(db, u, bid, q):
    m = re.search(r"(\d+)\s*(day|week|month)", q)
    days = 30
    if m:
        days = int(m.group(1)) * {"day": 1, "week": 7, "month": 30}[m.group(2)]
    today = dt.date.today(); lim = today + dt.timedelta(days=days)
    bs = db.query(Batch).filter(Batch.tenant_id == u.tenant_id, Batch.branch_id == bid, Batch.expiry_date <= lim).order_by(Batch.expiry_date).all()
    sm = stock_map(db, u.tenant_id, bid, [b.id for b in bs])
    names = {x.id: x.name for x in db.query(Medicine).filter(Medicine.id.in_([b.medicine_id for b in bs] or [0]))}
    rows = [{"medicine": names[b.medicine_id], "batch_no": b.batch_no, "expiry": b.expiry_date.isoformat(), "qty": sm.get(b.id, 0), "expired": b.expiry_date < today,
             "value_at_cost": str(D(sm.get(b.id, 0)) * b.purchase_rate)} for b in bs if sm.get(b.id, 0) > 0]
    ans = f"{len(rows)} batch(es) with stock expire within {days} days" + (f" ({sum(r['expired'] for r in rows)} already expired)." if rows else ".")
    return ans, rows, "batches, stock ledger"


def _low(db, u, bid, q):
    today = dt.date.today(); sm = stock_map(db, u.tenant_id, bid)
    avail: dict[int, int] = {}
    for b in db.query(Batch).filter_by(tenant_id=u.tenant_id, branch_id=bid):
        if b.expiry_date >= today:
            avail[b.medicine_id] = avail.get(b.medicine_id, 0) + max(sm.get(b.id, 0), 0)
    rows = [{"medicine": m.name, "available": avail.get(m.id, 0), "reorder_level": m.reorder_level} for m in db.query(Medicine).filter_by(tenant_id=u.tenant_id, archived=False)
            if avail.get(m.id, 0) <= m.reorder_level]
    rows.sort(key=lambda r: r["available"])
    return f"{len(rows)} medicine(s) are at or below their reorder level.", rows, "stock ledger, reorder levels"


def _top(db, u, bid, q):
    since = dt.datetime.now(dt.timezone.utc) - dt.timedelta(days=30)
    r = db.query(Medicine.name, func.sum(SalesLine.qty - SalesLine.returned_qty).label("n")).join(SalesLine, SalesLine.medicine_id == Medicine.id).join(SalesInvoice).filter(
        SalesInvoice.tenant_id == u.tenant_id, SalesInvoice.branch_id == bid, SalesInvoice.created_at >= since).group_by(Medicine.name).order_by(func.sum(SalesLine.qty - SalesLine.returned_qty).desc()).limit(5).all()
    rows = [{"medicine": n, "units_sold_30d": int(c or 0)} for n, c in r]
    return ("Top sellers in the last 30 days (units, net of returns)." if rows else "No sales recorded in the last 30 days."), rows, "sales invoices"


def _sales_today(db, u, bid, q):
    a = dt.datetime.combine(dt.date.today(), dt.time.min, tzinfo=dt.timezone.utc)
    n, tot = db.query(func.count(SalesInvoice.id), func.coalesce(func.sum(SalesInvoice.total), 0)).filter(SalesInvoice.tenant_id == u.tenant_id, SalesInvoice.branch_id == bid, SalesInvoice.created_at >= a).one()
    return f"Today: {n} bill(s), total {D(tot):.2f} INR (before returns).", [{"bills": int(n), "total": str(D(tot))}], "sales invoices"


def _reorder(db, u, bid, q):
    ans, rows, _ = _low(db, u, bid, q)
    return ans + " Open Purchase > Reorder suggestions for suggested quantities (rule-based on 30-day sales).", rows, "stock ledger, reorder levels"


def _alternatives(db, u, bid, q):
    m, hits = _med(db, u.tenant_id, q)
    if not m:
        return "I could not identify that medicine in your catalogue. Try the exact brand name.", [{"closest": [h[1].name for h in hits]}], "catalogue"
    r = alt.find_alternatives(db, u.tenant_id, bid, m)
    alts = [a for a in r["brand_alternatives"] if a["available"] > 0]
    if not alts:
        return f"No in-stock exact-composition alternative for {m.name} ({m.composition_text}).", [], "catalogue composition key, stock ledger"
    c = alts[0]
    return (f"Same composition as {m.name} ({m.composition_text}): {c['name']} by {c['manufacturer']}, selling price {c['selling_price']} vs {m.selling_price}, {c['available']} in stock. "
            "Exact composition match only; a pharmacist confirms substitution."), alts[:5], "catalogue composition key, stock ledger"


def _stock(db, u, bid, q):
    m, _ = _med(db, u.tenant_id, q)
    if not m:
        return "I could not identify that medicine in your catalogue.", [], "catalogue"
    i = alt.stock_info(db, u.tenant_id, bid, [m], dt.date.today())[m.id]
    return f"{m.name}: {i['available']} unit(s) sellable across {len([b for b in i['batches'] if not b['expired']])} batch(es).", i["batches"], "stock ledger"


def _info(db, u, bid, q):
    m, _ = _med(db, u.tenant_id, q)
    if not m:
        return "I could not identify that medicine in your catalogue.", [], "catalogue"
    flag = {"demo": "SYNTHETIC DEMO DATA (not real medicine information)", "manual": "entered by your staff", "import": "imported by your staff", "external": "from an external provider"}.get(m.source, m.source)
    ver = "reviewed by your team" if m.verified else "not yet reviewed"
    d = {"name": m.name, "composition": m.composition_text, "strength": m.strength, "dosage_form": m.dosage_form, "manufacturer": m.manufacturer, "rx_class": m.rx_class, "data_source": m.source, "verified": m.verified}
    return f"{m.name}: {m.composition_text}, {m.dosage_form}, {m.manufacturer or 'manufacturer not recorded'}. Source: {flag}; {ver}. This is catalogue data, not medical advice.", [d], "catalogue"


# (regex, handler, required permission, plan feature note)
INTENTS = [
    (r"expir|expiry|near.?expiry", _expiring, "inventory.read"),
    (r"top.?sell|best.?sell|most sold|fast.?moving|selling the most", _top, "dashboard.read"),
    (r"sales (today|so far)|today'?s sales|how are sales|sales performance|revenue|how much did we sell", _sales_today, "dashboard.read"),
    (r"reorder|purchase suggestion|what (should|do) i (buy|order)|order list", _reorder, "purchase.read"),
    (r"low stock|running low|shortage|out of stock|running out|short on", _low, "inventory.read"),
    (r"alternativ|substitut|cheaper|generic|same composition|equivalent", _alternatives, "alternatives.read"),
    (r"composition|ingredient|what is in|contain|tell me about|info on|information on", _info, "medicine.read"),
    (r"in stock|do we have|stock of|how many|available", _stock, "inventory.read"),
]


def ask(db: Session, u: User, branch_id: int, question: str) -> dict:
    q = question.lower().strip()
    for pat, fn, perm in INTENTS:
        if re.search(pat, q):
            if not has(u, perm):
                return {"intent": fn.__name__.strip("_"), "answer": "Your role does not have access to that information.", "data": [], "source": None, "allowed": False}
            ans, rows, src = fn(db, u, branch_id, q)
            return {"intent": fn.__name__.strip("_"), "answer": ans, "data": rows, "source": src, "allowed": True, "generated_by": "rules (no AI model)"}
    return {"intent": None, "answer": "I can answer these kinds of questions from your store's data:", "data": [], "suggestions": MENU, "source": None, "allowed": True}
