from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy.orm import Session
from ..models import Medicine, MedicineIngredient
from .composition import parse_composition, composition_key

FIELDS = ["name", "brand", "generic_name", "therapeutic_class", "strength", "dosage_form", "route", "release", "manufacturer",
          "category", "hsn", "gst_pct", "barcode", "pack_size", "uom", "mrp", "purchase_price", "selling_price", "rx_class",
          "storage", "description", "image_url", "reorder_level"]
VALID_FORMS = {"tablet", "capsule", "syrup", "injection", "drops", "cream", "ointment", "powder", "device", "other"}
VALID_RX = {"OTC", "H", "H1", "X"}


def apply_fields(m: Medicine, data: dict) -> None:
    for f in FIELDS:
        if f in data and data[f] is not None:
            setattr(m, f, data[f])
    if "composition" in data and data["composition"]:
        ings = parse_composition(data["composition"])
        m.composition_text = data["composition"]
        m.ingredients = [MedicineIngredient(ingredient=i["ingredient"], amount_mg=i["amount_mg"], unit=i["unit"]) for i in ings]
        m.composition_key = composition_key(ings, m.dosage_form or "tablet", m.route or "oral", m.release or "immediate")
    if not m.generic_name and m.ingredients:
        m.generic_name = " + ".join(i.ingredient.title() for i in m.ingredients)
    if not m.selling_price:
        m.selling_price = m.mrp


def validate(data: dict) -> list[str]:
    errs = []
    if not str(data.get("name", "")).strip():
        errs.append("name is required")
    try:
        parse_composition(data.get("composition", ""))
    except ValueError as e:
        errs.append(str(e))
    try:
        if Decimal(str(data.get("mrp", ""))) <= 0:
            errs.append("mrp must be above 0")
    except Exception:
        errs.append("mrp must be a number")
    if str(data.get("dosage_form", "tablet")).lower() not in VALID_FORMS:
        errs.append(f"dosage_form must be one of {sorted(VALID_FORMS)}")
    if str(data.get("rx_class", "OTC")) not in VALID_RX:
        errs.append("rx_class must be OTC, H, H1 or X")
    for k in ("gst_pct", "purchase_price", "selling_price"):
        if data.get(k) not in (None, ""):
            try:
                if Decimal(str(data[k])) < 0:
                    errs.append(f"{k} must not be negative")
            except Exception:
                errs.append(f"{k} must be a number")
    return errs


def create_medicine(db: Session, tenant_id: int, data: dict, source="manual", verified=False) -> Medicine:
    data = {**data, "dosage_form": str(data.get("dosage_form") or "tablet").lower(), "route": str(data.get("route") or "oral").lower(),
            "release": str(data.get("release") or "immediate").lower()}
    errs = validate(data)
    if errs:
        raise HTTPException(422, errs)
    bc = (data.get("barcode") or "").strip() or None
    data["barcode"] = bc
    m = Medicine(tenant_id=tenant_id, source=source, verified=verified, mrp=Decimal(str(data["mrp"])))
    apply_fields(m, data)
    m.mrp = Decimal(str(data["mrp"]))
    dup = find_duplicate(db, tenant_id, m)
    if dup:
        raise HTTPException(409, f"Duplicate of existing medicine #{dup.id} ({dup.name})")
    db.add(m)
    db.flush()
    return m


def find_duplicate(db: Session, tenant_id: int, m: Medicine, ignore_id: int | None = None):
    q = db.query(Medicine).filter(Medicine.tenant_id == tenant_id, Medicine.archived == False)  # noqa: E712
    if ignore_id:
        q = q.filter(Medicine.id != ignore_id)
    if m.barcode:
        hit = q.filter(Medicine.barcode == m.barcode).first()
        if hit:
            return hit
    return q.filter(Medicine.composition_key == m.composition_key, Medicine.brand == m.brand,
                    Medicine.manufacturer == m.manufacturer, Medicine.name == m.name).first()
