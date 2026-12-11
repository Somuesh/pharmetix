"""Matching of external candidates against the pharmacy's own catalogue. Deterministic; fuzzy name only flags 'possible' duplicates."""
import difflib, re
from sqlalchemy.orm import Session
from ..models import Medicine
from .composition import parse_composition, composition_key


def _n(s): return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def candidate_key(c: dict):
    try:
        ings = parse_composition(c.get("composition", ""))
    except ValueError:
        return None
    return composition_key(ings, (c.get("dosage_form") or "tablet"), (c.get("route") or "oral"), (c.get("release") or "immediate"))


def match_candidate(db: Session, tenant_id: int, c: dict) -> dict:
    """status: duplicate | possible_match | new. same_composition lists catalogue products with an identical composition key
    (these are brand alternatives, not duplicates)."""
    meds = db.query(Medicine).filter_by(tenant_id=tenant_id, archived=False).all()
    key = candidate_key(c)
    reasons, status, mid = [], "new", None
    bc = (c.get("barcode") or "").strip()
    for m in meds:
        if bc and m.barcode == bc:
            return {"status": "duplicate", "medicine_id": m.id, "reasons": ["same barcode"], "same_composition": [], "composition_key": key}
        if c.get("external_id") and m.external_id == str(c["external_id"]) and m.source_provider:
            return {"status": "duplicate", "medicine_id": m.id, "reasons": ["already imported from this provider"], "same_composition": [], "composition_key": key}
    same = [m for m in meds if key and m.composition_key == key]
    for m in same:
        if _n(m.brand or m.name) == _n(c.get("brand") or c.get("name")) and _n(m.manufacturer) == _n(c.get("manufacturer")):
            return {"status": "duplicate", "medicine_id": m.id, "reasons": ["same composition, brand and manufacturer"], "same_composition": [x.id for x in same if x.id != m.id], "composition_key": key}
    nm = _n(c.get("name"))
    for m in meds:
        r = difflib.SequenceMatcher(None, nm, _n(m.name)).ratio()
        if r >= 0.88 and (not key or m.composition_key == key or not m.composition_key):
            status, mid = "possible_match", m.id
            reasons.append(f"name is {int(r * 100)}% similar to '{m.name}'")
            break
    if not key:
        reasons.append("composition could not be read; reviewer must supply it before verification")
    return {"status": status, "medicine_id": mid, "reasons": reasons, "same_composition": [m.id for m in same], "composition_key": key}
