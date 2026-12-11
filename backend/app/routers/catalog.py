import csv, io
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Query
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy.orm import Session
from ..db import get_db
from ..deps import require, branch_for, audit, feature
from ..models import Medicine, User, ProviderConfig, ExternalCandidate
from ..security import encrypt
from ..services import catalog, alternatives, importer
from ..services.ledger import stock_map
from ..models import Batch

router = APIRouter()


def med_dict(m: Medicine, available: int | None = None):
    d = {c: (str(getattr(m, c)) if isinstance(getattr(m, c), Decimal) else getattr(m, c)) for c in
         ["id", "name", "brand", "generic_name", "composition_text", "therapeutic_class", "strength", "dosage_form", "route", "release", "manufacturer",
          "category", "hsn", "gst_pct", "barcode", "pack_size", "uom", "mrp", "purchase_price", "selling_price", "rx_class", "storage", "description",
          "image_url", "reorder_level", "source", "verified", "archived"]}
    if available is not None:
        d["available"] = available
    return d


class MedicineIn(BaseModel):
    name: str
    brand: str = ""
    composition: str
    strength: str = ""
    dosage_form: str = "tablet"
    route: str = "oral"
    release: str = "immediate"
    manufacturer: str = ""
    category: str = "tablets"
    therapeutic_class: str = ""
    generic_name: str = ""
    hsn: str = "3004"
    gst_pct: Decimal = Decimal(12)
    barcode: str | None = None
    pack_size: str = ""
    uom: str = "unit"
    mrp: Decimal
    purchase_price: Decimal = Decimal(0)
    selling_price: Decimal = Decimal(0)
    rx_class: str = "OTC"
    storage: str = ""
    description: str = ""
    image_url: str = ""
    reorder_level: int = 20


@router.get("/medicines", tags=["medicines"])
def list_medicines(q: str = "", archived: bool = False, branch_id: int | None = None, u: User = Depends(require("medicine.read")), db: Session = Depends(get_db)):
    bid = branch_for(u, db, branch_id)
    qs = db.query(Medicine).filter_by(tenant_id=u.tenant_id, archived=archived)
    if q:
        like = f"%{q.lower()}%"
        qs = qs.filter((Medicine.name.ilike(like)) | (Medicine.brand.ilike(like)) | (Medicine.generic_name.ilike(like)) | (Medicine.barcode == q) | (Medicine.composition_text.ilike(like)))
    meds = qs.order_by(Medicine.name).limit(500).all()
    batches = db.query(Batch).filter(Batch.tenant_id == u.tenant_id, Batch.branch_id == bid, Batch.medicine_id.in_([m.id for m in meds] or [0])).all()
    sm = stock_map(db, u.tenant_id, bid, [b.id for b in batches])
    import datetime as dt
    avail = {}
    for b in batches:
        if b.expiry_date >= dt.date.today():
            avail[b.medicine_id] = avail.get(b.medicine_id, 0) + max(sm.get(b.id, 0), 0)
    return [med_dict(m, avail.get(m.id, 0)) for m in meds]


@router.post("/medicines", tags=["medicines"], status_code=201)
def add_medicine(p: MedicineIn, u: User = Depends(require("medicine.write")), db: Session = Depends(get_db)):
    m = catalog.create_medicine(db, u.tenant_id, p.model_dump())
    audit(db, u, "medicine.create", "medicine", m.id, m.name)
    db.commit()
    return med_dict(m)


@router.patch("/medicines/{mid}", tags=["medicines"])
def edit_medicine(mid: int, p: dict, u: User = Depends(require("medicine.write")), db: Session = Depends(get_db)):
    m = db.get(Medicine, mid)
    if not m or m.tenant_id != u.tenant_id:
        raise HTTPException(404, "Medicine not found")
    unknown = set(p) - set(catalog.FIELDS) - {"composition"}
    if unknown:
        raise HTTPException(422, f"Unknown fields: {sorted(unknown)}")
    if "composition" in p or "dosage_form" in p or "route" in p or "release" in p:
        p.setdefault("composition", m.composition_text)
    catalog.apply_fields(m, p)
    if p.get("mrp") is not None:
        m.mrp = Decimal(str(p["mrp"]))
    audit(db, u, "medicine.edit", "medicine", m.id, ",".join(p))
    db.commit()
    return med_dict(m)


@router.post("/medicines/{mid}/archive", tags=["medicines"])
def archive(mid: int, u: User = Depends(require("medicine.write")), db: Session = Depends(get_db)):
    m = db.get(Medicine, mid)
    if not m or m.tenant_id != u.tenant_id:
        raise HTTPException(404, "Medicine not found")
    m.archived = True
    audit(db, u, "medicine.archive", "medicine", mid, m.name)
    db.commit()
    return {"ok": True}


@router.get("/medicines/search", tags=["medicines"])
def fuzzy(q: str = Query(min_length=2), u: User = Depends(require("medicine.read")), db: Session = Depends(get_db)):
    """Tolerates spelling mistakes. Search only; it never decides equivalence."""
    return [{**med_dict(m), "match": round(s, 2)} for s, m in alternatives.fuzzy_find(db, u.tenant_id, q)]


@router.get("/alternatives", tags=["alternatives"])
def alts(medicine_id: int | None = None, q: str | None = None, branch_id: int | None = None,
         u: User = Depends(require("alternatives.read")), _f: User = Depends(feature("alternatives")), db: Session = Depends(get_db)):
    bid = branch_for(u, db, branch_id)
    if medicine_id:
        m = db.get(Medicine, medicine_id)
        if not m or m.tenant_id != u.tenant_id:
            raise HTTPException(404, "Medicine not found")
    elif q:
        hits = alternatives.fuzzy_find(db, u.tenant_id, q, 1)
        if not hits:
            raise HTTPException(404, "No medicine matches that search")
        m = hits[0][1]
    else:
        raise HTTPException(422, "Give medicine_id or q")
    return alternatives.find_alternatives(db, u.tenant_id, bid, m)


@router.post("/import/medicines", tags=["import"])
async def import_meds(file: UploadFile = File(...), commit: bool = False, u: User = Depends(require("import.write")), db: Session = Depends(get_db)):
    rows = importer.read_rows(file.filename or "", await file.read())
    rep = importer.import_medicines(db, u.tenant_id, rows, commit)
    if commit:
        audit(db, u, "import.medicines", "import", "", f"{rep['created']} created, {len(rep['failed'])} failed")
        db.commit()
    return rep


@router.post("/import/opening-stock", tags=["import"])
async def import_stock(file: UploadFile = File(...), commit: bool = False, branch_id: int | None = None, u: User = Depends(require("import.write")), db: Session = Depends(get_db)):
    bid = branch_for(u, db, branch_id)
    rows = importer.read_rows(file.filename or "", await file.read())
    rep = importer.import_opening_stock(db, u.tenant_id, bid, u.id, rows, commit)
    if commit:
        audit(db, u, "import.opening_stock", "import", "", f"{rep['created']} batches")
        db.commit()
    return rep


@router.get("/export/medicines", tags=["import"])
def export_meds(u: User = Depends(require("medicine.read")), db: Session = Depends(get_db)):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(importer.MED_COLS)
    for m in db.query(Medicine).filter_by(tenant_id=u.tenant_id, archived=False).order_by(Medicine.name):
        w.writerow([m.composition_text if c == "composition" else getattr(m, c) for c in importer.MED_COLS])
    buf.seek(0)
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=medicines.csv"})
