"""CSV / Excel import with a validation report. dry_run validates only; commit inserts valid rows."""
import csv, io, datetime as dt
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy.orm import Session
from openpyxl import load_workbook
from ..models import Medicine, Batch
from . import catalog, ledger
from .composition import parse_composition, composition_key

MED_COLS = ["name", "brand", "composition", "strength", "dosage_form", "route", "release", "manufacturer", "category", "therapeutic_class",
            "hsn", "gst_pct", "barcode", "pack_size", "mrp", "purchase_price", "selling_price", "rx_class", "reorder_level"]
STOCK_COLS = ["barcode", "batch_no", "expiry_date", "mrp", "purchase_rate", "qty", "mfg_date"]


def read_rows(filename: str, raw: bytes) -> list[dict]:
    if filename.lower().endswith((".xlsx", ".xlsm")):
        ws = load_workbook(io.BytesIO(raw), read_only=True, data_only=True).active
        rows = list(ws.iter_rows(values_only=True))
        head = [str(c or "").strip().lower() for c in rows[0]] if rows else []
        return [{h: ("" if v is None else v) for h, v in zip(head, r)} for r in rows[1:] if any(v not in (None, "") for v in r)]
    if filename.lower().endswith(".csv"):
        text = raw.decode("utf-8-sig")
        return [{(k or "").strip().lower(): (v or "").strip() for k, v in r.items()} for r in csv.DictReader(io.StringIO(text))]
    raise HTTPException(415, "Upload a .csv or .xlsx file")


def import_medicines(db: Session, tenant_id: int, rows: list[dict], commit: bool) -> dict:
    ok, failed, dups, seen_bc = [], [], [], set()
    for n, r in enumerate(rows, start=2):  # row 1 is the header
        data = {k: r.get(k) for k in MED_COLS if r.get(k) not in (None, "")}
        errs = catalog.validate({**data, "dosage_form": str(data.get("dosage_form", "tablet")).lower()})
        if data.get("barcode") and str(data["barcode"]) in seen_bc:
            errs.append("barcode repeated inside this file")
        if errs:
            failed.append({"row": n, "name": data.get("name", ""), "errors": errs})
            continue
        probe = Medicine(tenant_id=tenant_id, name=data["name"], brand=data.get("brand", ""), manufacturer=data.get("manufacturer", ""), mrp=Decimal(str(data["mrp"])),
                         barcode=str(data["barcode"]) if data.get("barcode") else None)
        ings = parse_composition(data["composition"])
        probe.composition_key = composition_key(ings, str(data.get("dosage_form", "tablet")), str(data.get("route", "oral")), str(data.get("release", "immediate")))
        hit = catalog.find_duplicate(db, tenant_id, probe)
        if hit:
            dups.append({"row": n, "name": data["name"], "duplicate_of": hit.id})
            continue
        if data.get("barcode"):
            seen_bc.add(str(data["barcode"]))
        ok.append((n, data))
    created = 0
    if commit:
        for n, data in ok:
            catalog.create_medicine(db, tenant_id, {**data, "barcode": str(data["barcode"]) if data.get("barcode") else None}, source="import", verified=False)
            created += 1
    return {"total_rows": len(rows), "valid": len(ok), "failed": failed, "duplicates": dups, "created": created, "committed": commit}


def import_opening_stock(db: Session, tenant_id: int, branch_id: int, user_id: int, rows: list[dict], commit: bool) -> dict:
    ok, failed = [], []
    meds = {m.barcode: m for m in db.query(Medicine).filter_by(tenant_id=tenant_id, archived=False) if m.barcode}
    for n, r in enumerate(rows, start=2):
        errs = []
        m = meds.get(str(r.get("barcode", "")).strip())
        if not m:
            errs.append("barcode does not match any medicine in the catalogue")
        try:
            exp = r["expiry_date"] if isinstance(r.get("expiry_date"), (dt.date, dt.datetime)) else dt.date.fromisoformat(str(r.get("expiry_date")))
            exp = exp.date() if isinstance(exp, dt.datetime) else exp
        except Exception:
            errs.append("expiry_date must be YYYY-MM-DD"); exp = None
        try:
            qty = int(r.get("qty")); assert qty > 0
        except Exception:
            errs.append("qty must be a whole number above 0"); qty = 0
        for k in ("mrp", "purchase_rate"):
            try:
                assert Decimal(str(r.get(k))) >= 0
            except Exception:
                errs.append(f"{k} must be a number")
        if not str(r.get("batch_no", "")).strip():
            errs.append("batch_no is required")
        if exp and exp < dt.date.today():
            errs.append("batch is already expired")
        (failed.append({"row": n, "errors": errs}) if errs else ok.append((m, r, exp, qty)))
    created = 0
    if commit:
        for m, r, exp, qty in ok:
            b = db.query(Batch).filter_by(tenant_id=tenant_id, branch_id=branch_id, medicine_id=m.id, batch_no=str(r["batch_no"]).strip()).first()
            if not b:
                b = Batch(tenant_id=tenant_id, branch_id=branch_id, medicine_id=m.id, batch_no=str(r["batch_no"]).strip(), expiry_date=exp,
                          mrp=Decimal(str(r["mrp"])), purchase_rate=Decimal(str(r["purchase_rate"])))
                db.add(b); db.flush()
            ledger.move(db, tenant_id=tenant_id, batch=b, qty=qty, reason="opening", ref_type="import", user_id=user_id)
            created += 1
    return {"total_rows": len(rows), "valid": len(ok), "failed": failed, "created": created, "committed": commit}
