"""Smart Medicine Alternatives.
Exact and brand matching is deterministic (structured composition key). Fuzzy name search only helps find the
requested product; it never decides equivalence. Therapeutic alternatives are listed apart and always need review."""
import datetime as dt
import difflib, re
from decimal import Decimal
from sqlalchemy.orm import Session
from ..models import Medicine, Batch
from .ledger import stock_map


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9 ]", " ", (s or "").lower()).strip()


def fuzzy_find(db: Session, tenant_id: int, q: str, limit=5) -> list[tuple[float, Medicine]]:
    nq = _norm(q)
    scored = []
    for m in db.query(Medicine).filter_by(tenant_id=tenant_id, archived=False):
        names = [_norm(m.name), _norm(m.brand), _norm(m.generic_name), _norm(m.composition_text)]
        best = 0.0
        for n in filter(None, names):
            r = difflib.SequenceMatcher(None, nq, n).ratio()
            if nq and nq in n:
                r = max(r, 0.9)
            if m.barcode and nq == _norm(m.barcode):
                r = 1.0
            best = max(best, r)
        if best >= 0.55:
            scored.append((best, m))
    return sorted(scored, key=lambda x: -x[0])[:limit]


def stock_info(db: Session, tenant_id: int, branch_id: int, meds: list[Medicine], today: dt.date) -> dict[int, dict]:
    ids = [m.id for m in meds]
    batches = db.query(Batch).filter(Batch.tenant_id == tenant_id, Batch.branch_id == branch_id, Batch.medicine_id.in_(ids)).all() if ids else []
    sm = stock_map(db, tenant_id, branch_id, [b.id for b in batches])
    info = {i: {"available": 0, "batches": []} for i in ids}
    for b in sorted(batches, key=lambda b: b.expiry_date):
        q = sm.get(b.id, 0)
        if q <= 0:
            continue
        sellable = b.expiry_date >= today
        info[b.medicine_id]["batches"].append({"batch_id": b.id, "batch_no": b.batch_no, "qty": q, "expiry": b.expiry_date.isoformat(),
                                               "purchase_rate": str(b.purchase_rate), "mrp": str(b.mrp), "expired": not sellable})
        if sellable:
            info[b.medicine_id]["available"] += q
    return info


def _card(m: Medicine, info: dict, base: Medicine | None):
    d = {"id": m.id, "name": m.name, "brand": m.brand, "manufacturer": m.manufacturer, "composition": m.composition_text,
         "strength": m.strength, "dosage_form": m.dosage_form, "route": m.route, "release": m.release, "mrp": str(m.mrp),
         "purchase_price": str(m.purchase_price), "selling_price": str(m.selling_price), "available": info["available"],
         "batches": info["batches"], "data_source": m.source, "verified": m.verified}
    if base:
        diff = (Decimal(base.selling_price) - Decimal(m.selling_price)).quantize(Decimal("0.01"))
        d["price_difference"] = str(diff)
        d["saving_per_unit"] = str(max(diff, Decimal("0.00")))
        d["saving_pct"] = str((diff / Decimal(base.selling_price) * 100).quantize(Decimal("0.1"))) if base.selling_price and diff > 0 else "0.0"
    return d


def explain(base: Medicine, alt: Medicine) -> str:
    notes = []
    if alt.manufacturer != base.manufacturer:
        notes.append(f"made by {alt.manufacturer or 'an unlisted manufacturer'} instead of {base.manufacturer or 'an unlisted manufacturer'}")
    if alt.brand != base.brand:
        notes.append(f"sold under the brand {alt.brand or alt.name}")
    if alt.pack_size != base.pack_size:
        notes.append(f"pack is {alt.pack_size or 'unspecified'} (requested: {base.pack_size or 'unspecified'})")
    return "Same composition, strength, form, route and release as the requested product; " + ("; ".join(notes) or "no other differences recorded") + "."


def find_alternatives(db: Session, tenant_id: int, branch_id: int, medicine: Medicine, today: dt.date | None = None) -> dict:
    today = today or dt.date.today()
    cands = db.query(Medicine).filter(Medicine.tenant_id == tenant_id, Medicine.archived == False, Medicine.id != medicine.id).all()  # noqa: E712
    exact = [m for m in cands if m.composition_key == medicine.composition_key]
    ther = [m for m in cands if m.therapeutic_class and m.therapeutic_class == medicine.therapeutic_class and m.composition_key != medicine.composition_key]
    info = stock_info(db, tenant_id, branch_id, [medicine, *exact, *ther], today)
    brand_alts = sorted([m for m in exact if info[m.id]["available"] > 0 and (m.brand != medicine.brand or m.manufacturer != medicine.manufacturer)],
                        key=lambda m: Decimal(m.selling_price))
    return {
        "requested": _card(medicine, info[medicine.id], None),
        "exact_composition": [_card(m, info[m.id], medicine) for m in sorted(exact, key=lambda m: Decimal(m.selling_price))],
        "brand_alternatives": [{**_card(m, info[m.id], medicine), "explanation": explain(medicine, m)} for m in brand_alts],
        "therapeutic_alternatives": [{**_card(m, info[m.id], medicine), "requires_pharmacist_review": True,
                                      "note": "Different ingredient. Not a generic equivalent. Needs pharmacist review and prescription verification."}
                                     for m in ther if info[m.id]["available"] > 0],
        "notice": "Matches come from structured catalogue data and this store's ledger. Not a prescribing recommendation.",
    }


def find_alternatives_for_key(db: Session, tenant_id: int, branch_id: int, key: str, ext: dict, today: dt.date | None = None) -> dict:
    """External product (not in this catalogue): list every catalogue product with the identical composition key and compare
    them with this store's actual stock. The external MRP, if any, is only a reference figure."""
    today = today or dt.date.today()
    exact = db.query(Medicine).filter(Medicine.tenant_id == tenant_id, Medicine.archived == False, Medicine.composition_key == key).all()  # noqa: E712
    info = stock_info(db, tenant_id, branch_id, exact, today)
    ref = None
    try:
        ref = Decimal(str(ext.get("mrp"))) if ext.get("mrp") else None
    except Exception:
        ref = None
    def card(m):
        d = _card(m, info[m.id], None)
        if ref:
            diff = (ref - Decimal(m.mrp)).quantize(Decimal("0.01"))
            d["mrp_vs_external_reference"] = str(diff)
        return d
    in_stock = sorted([m for m in exact if info[m.id]["available"] > 0], key=lambda m: Decimal(m.selling_price))
    return {"requested_external": {k: ext.get(k, "") for k in ("name", "brand", "manufacturer", "composition", "strength", "dosage_form", "mrp")},
            "in_catalogue": bool(exact),
            "exact_composition": [card(m) for m in sorted(exact, key=lambda m: Decimal(m.selling_price))],
            "available_in_store": [card(m) for m in in_stock],
            "therapeutic_alternatives": [],
            "notice": ("This product is not in your catalogue. " if not exact else "") + "Matches are exact on ingredient, strength, form, route and release. Store stock, batches, expiry, MRP and selling price are from your own records."}
