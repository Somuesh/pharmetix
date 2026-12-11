import hashlib, httpx
from decimal import Decimal
from fastapi import HTTPException
from sqlalchemy.orm import Session
from ..models import ExternalCandidate, Medicine, ProviderConfig, User
from ..security import decrypt
from ..providers import generic_rest, rxnorm, filemap
from ..providers.base import ProviderError, ProviderUnavailable, validate_base_url
from ..providers.resilience import cached_search, now
from . import catalog, matching, alternatives
from .composition import parse_composition

# Documented facts only. Anything not published by the vendor is left for the operator to fill from the vendor's docs.
PRESETS = {
    "rxnorm": {"kind": "rxnorm", "name": "RxNorm (NLM)", "base_url": "https://rxnav.nlm.nih.gov/REST", "settings": {},
               "needs": [], "notes": "US drug names/strengths; no Indian brands, manufacturers or prices. No API key. Keep the NLM attribution visible."},
    "drugsetu": {"kind": "generic_rest", "name": "DrugSetu", "base_url": "https://api.drugsetu.in",
                 "settings": {"search_path": "/v1/medicines/search", "key_header": "X-API-Key"},
                 "needs": ["settings.query_param", "settings.results_path", "settings.field_map"],
                 "notes": "Search URL and X-API-Key header are on the vendor's public page; the response schema, pricing and commercial terms are not public (docs are behind login). Obtain an account and a written licence before enabling."},
}


def transport_client(client: httpx.Client | None):
    return client or httpx.Client(follow_redirects=False)


def api_key(cfg: ProviderConfig) -> str:
    return decrypt(cfg.api_key_enc) if cfg.api_key_enc else ""


def check_config(cfg_kind: str, base_url: str, settings: dict) -> list[str]:
    if cfg_kind == "generic_rest":
        return generic_rest.validate_settings(base_url, settings)
    if cfg_kind == "rxnorm":
        return []
    if cfg_kind == "file":
        return []
    return [f"unknown kind '{cfg_kind}'"]


def run_search(db: Session, cfg: ProviderConfig, q: str, *, client=None, force_refresh=False, sleep=None):
    if not cfg.enabled:
        raise ProviderUnavailable("provider is disabled")
    errs = check_config(cfg.kind, cfg.base_url, cfg.settings or {})
    if errs:
        raise ProviderUnavailable("provider is not fully configured: " + "; ".join(errs))
    key = api_key(cfg)
    c = transport_client(client)
    if cfg.kind == "rxnorm":
        fetch = lambda: rxnorm.search(c, q, cfg.timeout_s)
    elif cfg.kind == "generic_rest":
        fetch = lambda: generic_rest.search(c, cfg.base_url, key, cfg.settings, q, cfg.timeout_s)
    else:
        raise ProviderUnavailable("file providers are import-only")
    kw = {"sleep": sleep} if sleep else {}
    return cached_search(db, cfg, q, fetch, secrets=[key], force_refresh=force_refresh, **kw)


def annotate(db: Session, tenant_id: int, cands: list[dict]) -> list[dict]:
    out = []
    for c in cands:
        m = matching.match_candidate(db, tenant_id, c)
        out.append({**c, "match": {k: m[k] for k in ("status", "medicine_id", "reasons", "same_composition")}})
    return out


def _ext_id(c: dict) -> str:
    return str(c.get("external_id") or hashlib.sha1("|".join([c.get("name", ""), c.get("manufacturer", ""), c.get("composition", "")]).lower().encode()).hexdigest()[:20])


def stage(db: Session, tenant_id: int, provider_name: str, provider_id: int | None, cands: list[dict]) -> dict:
    new = updated = 0
    for c in cands:
        eid = _ext_id(c)
        c = {**c, "external_id": eid}
        row = db.query(ExternalCandidate).filter_by(tenant_id=tenant_id, provider=provider_name, external_id=eid).first()
        m = matching.match_candidate(db, tenant_id, c)
        if row:
            if row.payload != c:
                row.payload = c
                if row.status == "verified":
                    row.review_note = "Source data changed after verification; re-check before relying on it."
                updated += 1
            if row.status == "pending":
                row.match_status, row.match_medicine_id = m["status"], m["medicine_id"]
        else:
            db.add(ExternalCandidate(tenant_id=tenant_id, provider=provider_name, provider_id=provider_id, external_id=eid, payload=c,
                                     match_status=m["status"], match_medicine_id=m["medicine_id"]))
            new += 1
    db.flush()
    return {"new": new, "updated": updated}


def sync_provider(db: Session, cfg: ProviderConfig, *, client=None, sleep=None) -> dict:
    """Stage the results for each configured term. Failures for one term never stop the others."""
    total = {"new": 0, "updated": 0, "terms_ok": 0, "terms_failed": []}
    for term in cfg.sync_terms or []:
        try:
            res, meta = run_search(db, cfg, term, client=client, force_refresh=True, sleep=sleep)
        except ProviderError as e:
            total["terms_failed"].append({"term": term, "error": str(e)[:120]})
            if isinstance(e, ProviderUnavailable) or cfg.status == "circuit_open":
                break
            continue
        r = stage(db, cfg.tenant_id, cfg.name, cfg.id, res)
        total["new"] += r["new"]; total["updated"] += r["updated"]; total["terms_ok"] += 1
    cfg.last_sync_at = now()
    db.flush()
    return total


def unified_search(db: Session, user: User, q: str, branch_id: int, include_external: bool, *, client=None, sleep=None) -> dict:
    internal = []
    seen = set()
    for score, m in alternatives.fuzzy_find(db, user.tenant_id, q, 10):
        seen.add(m.id)
        internal.append((m, score))
    like = q.lower()
    for m in db.query(Medicine).filter_by(tenant_id=user.tenant_id, archived=False):
        if m.id not in seen and (like in (m.name or "").lower() or like in (m.generic_name or "").lower() or like in (m.composition_text or "").lower() or (m.barcode and q == m.barcode)):
            internal.append((m, 0.5)); seen.add(m.id)
    import datetime as dt
    info = alternatives.stock_info(db, user.tenant_id, branch_id, [m for m, _ in internal], dt.date.today())
    res = {"internal": [{"id": m.id, "name": m.name, "brand": m.brand, "manufacturer": m.manufacturer, "composition": m.composition_text, "strength": m.strength,
                         "dosage_form": m.dosage_form, "mrp": str(m.mrp), "selling_price": str(m.selling_price), "available": info[m.id]["available"],
                         "data_source": m.source, "verified": m.verified, "match": round(s, 2)} for m, s in sorted(internal, key=lambda x: -x[1])][:25],
           "external": [], "providers": []}
    if not include_external:
        return res
    for cfg in db.query(ProviderConfig).filter_by(tenant_id=user.tenant_id, enabled=True):
        st = {"provider": cfg.name, "ok": True, "cached": False, "stale": False, "warning": ""}
        try:
            cands, meta = run_search(db, cfg, q, client=client, sleep=sleep)
            st.update(meta)
            for c in annotate(db, user.tenant_id, cands):
                c = {k: v for k, v in c.items() if k != "image_url"}  # images are shown only after a reviewer confirms usage rights
                res["external"].append({**c, "provider": cfg.name, "provider_id": cfg.id})
        except ProviderError as e:
            st.update(ok=False, warning=str(e)[:160])
        res["providers"].append(st)
    return res


# ---------- verification ----------
def verify(db: Session, user: User, cand: ExternalCandidate, action: str, overrides: dict, note: str = "", force: bool = False) -> dict:
    if cand.status != "pending":
        raise HTTPException(409, f"Candidate is already {cand.status}")
    if action == "reject":
        cand.status, cand.reviewed_by, cand.review_note = "rejected", user.id, note[:200]
        return {"status": "rejected"}
    data = {**cand.payload, **{k: v for k, v in (overrides or {}).items() if v not in (None, "")}}
    m = matching.match_candidate(db, user.tenant_id, data)
    if action == "link":
        target = db.get(Medicine, overrides.get("medicine_id") or m["medicine_id"] or 0)
        if not target or target.tenant_id != user.tenant_id:
            raise HTTPException(422, "Choose the existing medicine to link to (overrides.medicine_id)")
        for f in ("generic_name", "manufacturer", "pack_size", "description", "image_url"):
            if not getattr(target, f) and data.get(f):
                setattr(target, f, data[f])
        target.source_provider, target.external_id = cand.provider, cand.external_id or ""
        cand.status, cand.medicine_id, cand.reviewed_by, cand.review_note = "linked", target.id, user.id, note[:200]
        return {"status": "linked", "medicine_id": target.id}
    if action != "accept":
        raise HTTPException(422, "action must be accept, link or reject")
    if m["status"] == "duplicate" and not force:
        raise HTTPException(409, {"message": "This looks like a duplicate of an existing medicine. Link it, or accept with force=true.", "match": m})
    try:
        parse_composition(data.get("composition", ""))
    except ValueError as e:
        raise HTTPException(422, f"Composition needs correction before verification: {e}")
    if not data.get("mrp"):
        raise HTTPException(422, "MRP is required: provide overrides.mrp from the pack or a verified price source")
    data["barcode"] = (data.get("barcode") or "").strip() or None
    med = catalog.create_medicine(db, user.tenant_id, {k: v for k, v in data.items() if k in catalog.FIELDS or k == "composition"}, source="external", verified=True)
    med.source_provider, med.external_id = cand.provider, cand.external_id or ""
    med.image_license_ok = bool((overrides or {}).get("image_license_ok", False))
    cand.status, cand.medicine_id, cand.reviewed_by, cand.review_note = "verified", med.id, user.id, note[:200]
    return {"status": "verified", "medicine_id": med.id}


# ---------- unified alternatives ----------
def alternatives_for_candidate(db: Session, tenant_id: int, branch_id: int, c: dict) -> dict:
    key = matching.candidate_key(c)
    if not key:
        raise HTTPException(422, "Composition could not be read, so exact matching is not possible")
    return alternatives.find_alternatives_for_key(db, tenant_id, branch_id, key, c)
