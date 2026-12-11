import json
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Query
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session
from ..db import get_db
from ..deps import require, branch_for, audit, feature
from ..models import ExternalCandidate, ProviderConfig, ProviderLog, User
from ..security import encrypt
from ..services import provider_service as ps, importer, alternatives
from ..providers.base import ProviderError
from ..providers.filemap import rows_to_candidates
from ..providers.rxnorm import RXNORM_ATTRIBUTION
from .catalog import med_dict

router = APIRouter()
api_gate = feature("api")


def cfg_dict(p: ProviderConfig):
    return {"id": p.id, "name": p.name, "kind": p.kind, "base_url": p.base_url, "enabled": p.enabled, "status": p.status, "has_key": bool(p.api_key_enc),
            "settings": p.settings, "timeout_s": p.timeout_s, "cache_ttl_h": p.cache_ttl_h, "sync_terms": p.sync_terms, "consecutive_failures": p.consecutive_failures,
            "circuit_open_until": p.circuit_open_until.isoformat() if p.circuit_open_until else None, "last_ok_at": p.last_ok_at.isoformat() if p.last_ok_at else None,
            "last_error": p.last_error, "last_sync_at": p.last_sync_at.isoformat() if p.last_sync_at else None,
            "attribution": RXNORM_ATTRIBUTION if p.kind == "rxnorm" else ""}


def get_cfg(db, u, pid) -> ProviderConfig:
    p = db.get(ProviderConfig, pid)
    if not p or p.tenant_id != u.tenant_id:
        raise HTTPException(404, "Provider not found")
    return p


class ProviderIn(BaseModel):
    name: str
    kind: str = "generic_rest"
    base_url: str = ""
    api_key: str = ""
    settings: dict = {}
    enabled: bool = False
    timeout_s: int = 10
    cache_ttl_h: int = 24
    sync_terms: list[str] = []


@router.get("/providers/presets", tags=["providers"])
def presets(u: User = Depends(require("providers.write"))):
    return ps.PRESETS


@router.post("/providers", tags=["providers"], status_code=201)
def add_provider(p: ProviderIn, u: User = Depends(require("providers.write")), _f: User = Depends(api_gate), db: Session = Depends(get_db)):
    if p.enabled:
        errs = ps.check_config(p.kind, p.base_url, p.settings)
        if errs:
            raise HTTPException(422, errs)
    elif p.kind == "generic_rest" and p.base_url:
        from ..providers.base import validate_base_url
        e = validate_base_url(p.base_url)
        if e:
            raise HTTPException(422, [e])
    pc = ProviderConfig(tenant_id=u.tenant_id, name=p.name, kind=p.kind, base_url=p.base_url, settings=p.settings, enabled=p.enabled,
                        timeout_s=max(1, min(p.timeout_s, 30)), cache_ttl_h=max(0, min(p.cache_ttl_h, 168)), sync_terms=p.sync_terms[:200],
                        api_key_enc=encrypt(p.api_key) if p.api_key else "", status="configured" if (p.api_key or p.kind != "generic_rest") else "unconfigured")
    db.add(pc); db.flush()
    audit(db, u, "provider.add", "provider", pc.id, f"{p.name} ({p.kind})")  # the key is never logged
    db.commit()
    return cfg_dict(pc)


@router.patch("/providers/{pid}", tags=["providers"])
def edit_provider(pid: int, p: dict, u: User = Depends(require("providers.write")), _f: User = Depends(api_gate), db: Session = Depends(get_db)):
    pc = get_cfg(db, u, pid)
    for k in ("base_url", "settings", "enabled", "timeout_s", "cache_ttl_h", "sync_terms", "name"):
        if k in p:
            setattr(pc, k, p[k])
    if p.get("api_key"):
        pc.api_key_enc = encrypt(p["api_key"])
    if pc.enabled:
        errs = ps.check_config(pc.kind, pc.base_url, pc.settings or {})
        if errs:
            db.rollback()
            raise HTTPException(422, errs)
    pc.consecutive_failures, pc.circuit_open_until = 0, None
    audit(db, u, "provider.edit", "provider", pid, ",".join(k for k in p if k != "api_key") + (",api_key" if p.get("api_key") else ""))
    db.commit()
    return cfg_dict(pc)


@router.get("/providers", tags=["providers"])
def providers(u: User = Depends(require("providers.write")), _f: User = Depends(api_gate), db: Session = Depends(get_db)):
    return [cfg_dict(p) for p in db.query(ProviderConfig).filter_by(tenant_id=u.tenant_id)]


@router.post("/providers/{pid}/test", tags=["providers"])
def test_provider(pid: int, q: str = "paracetamol", u: User = Depends(require("providers.write")), _f: User = Depends(api_gate), db: Session = Depends(get_db)):
    pc = get_cfg(db, u, pid)
    try:
        res, meta = ps.run_search(db, pc, q, force_refresh=True)
        db.commit()
        return {"ok": True, "results": len(res), "sample": ps.annotate(db, u.tenant_id, res[:3]), **meta}
    except ProviderError as e:
        db.commit()
        return {"ok": False, "error": str(e), "status": pc.status}


@router.post("/providers/{pid}/sync", tags=["providers"])
def sync(pid: int, u: User = Depends(require("providers.write")), _f: User = Depends(api_gate), db: Session = Depends(get_db)):
    pc = get_cfg(db, u, pid)
    r = ps.sync_provider(db, pc)
    audit(db, u, "provider.sync", "provider", pid, f"new {r['new']}, updated {r['updated']}, failed {len(r['terms_failed'])}")
    db.commit()
    return r


@router.post("/providers/import-file", tags=["providers"])
async def import_file(file: UploadFile = File(...), mapping: str = Form(...), provider_name: str = Form(...), commit: bool = Form(False),
                      u: User = Depends(require("import.write")), db: Session = Depends(get_db)):
    """Stage rows of a licensed data file (e.g. a purchased .xlsx) with an operator-supplied column mapping."""
    try:
        mp = json.loads(mapping)
        rows = importer.read_rows(file.filename or "", await file.read())
        ok, failed = rows_to_candidates(rows, mp)
    except (ValueError, json.JSONDecodeError) as e:
        raise HTTPException(422, str(e))
    res = {"rows": len(rows), "valid": len(ok), "failed": failed, "committed": commit}
    if commit:
        res.update(ps.stage(db, u.tenant_id, provider_name, None, ok))
        audit(db, u, "provider.file_import", "provider", provider_name, f"{len(ok)} staged")
        db.commit()
    return res


class CandidateIn(BaseModel):
    provider: str
    payload: dict


@router.post("/providers/candidates", tags=["providers"])
def stage_manual(p: CandidateIn, u: User = Depends(require("import.write")), db: Session = Depends(get_db)):
    r = ps.stage(db, u.tenant_id, p.provider, None, [p.payload])
    c = db.query(ExternalCandidate).filter_by(tenant_id=u.tenant_id, provider=p.provider).order_by(ExternalCandidate.id.desc()).first()
    db.commit()
    return {"id": c.id, "status": c.status, "match_status": c.match_status, **r}


@router.get("/providers/candidates", tags=["providers"])
def candidates(status: str = "pending", match: str | None = None, limit: int = Query(100, le=500), u: User = Depends(require("providers.verify")), db: Session = Depends(get_db)):
    q = db.query(ExternalCandidate).filter_by(tenant_id=u.tenant_id, status=status)
    if match:
        q = q.filter_by(match_status=match)
    return [{"id": c.id, "provider": c.provider, "status": c.status, "match_status": c.match_status, "match_medicine_id": c.match_medicine_id, "payload": c.payload,
             "review_note": c.review_note, "medicine_id": c.medicine_id} for c in q.order_by(ExternalCandidate.id).limit(limit)]


class Review(BaseModel):
    action: str  # accept | link | reject
    overrides: dict = {}
    note: str = ""
    force: bool = False


@router.post("/providers/candidates/{cid}/review", tags=["providers"])
def review(cid: int, p: Review, u: User = Depends(require("providers.verify")), db: Session = Depends(get_db)):
    c = db.get(ExternalCandidate, cid)
    if not c or c.tenant_id != u.tenant_id:
        raise HTTPException(404, "Candidate not found")
    r = ps.verify(db, u, c, p.action, p.overrides, p.note, p.force)
    audit(db, u, f"provider.{p.action}", "candidate", cid, f"{c.provider}:{c.external_id} -> {r.get('medicine_id', '')}")
    db.commit()
    return r


@router.post("/providers/candidates/{cid}/verify", tags=["providers"])
def verify_legacy(cid: int, u: User = Depends(require("providers.verify")), db: Session = Depends(get_db)):
    c = db.get(ExternalCandidate, cid)
    if not c or c.tenant_id != u.tenant_id:
        raise HTTPException(404, "Candidate not found")
    r = ps.verify(db, u, c, "accept", {})
    audit(db, u, "provider.accept", "candidate", cid, f"{c.provider}")
    db.commit()
    return med_dict(db.get(__import__("app.models", fromlist=["Medicine"]).Medicine, r["medicine_id"]))


@router.get("/search/medicines", tags=["search"])
def unified(q: str = Query(min_length=2), include_external: bool = True, branch_id: int | None = None,
            u: User = Depends(require("medicine.read")), db: Session = Depends(get_db)):
    """Searches the internal catalogue and every enabled provider. A failing provider never breaks the search."""
    from ..models import Tenant
    bid = branch_for(u, db, branch_id)
    ext = include_external and bool(db.get(Tenant, u.tenant_id).plan.features.get("api"))
    r = ps.unified_search(db, u, q, bid, ext)
    db.commit()
    if include_external and not ext:
        r["notice"] = "External medicine databases are part of the Enterprise plan."
    return r


@router.post("/alternatives/external", tags=["alternatives"])
def alt_external(payload: dict, branch_id: int | None = None, u: User = Depends(require("alternatives.read")), _f: User = Depends(feature("alternatives")), db: Session = Depends(get_db)):
    """Exact-composition matches in this catalogue (with live store stock) for an external search result."""
    return ps.alternatives_for_candidate(db, u.tenant_id, branch_for(u, db, branch_id), payload)


@router.get("/providers/usage", tags=["providers"])
def usage(u: User = Depends(require("providers.write")), _f: User = Depends(api_gate), db: Session = Depends(get_db)):
    rows = db.query(ProviderLog.provider_id, ProviderLog.outcome, func.count()).filter_by(tenant_id=u.tenant_id).group_by(ProviderLog.provider_id, ProviderLog.outcome).all()
    out: dict = {}
    for pid, o, n in rows:
        out.setdefault(pid, {})[o] = n
    return out
