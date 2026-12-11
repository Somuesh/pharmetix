"""Mapped file import: turns rows of a licensed data file (CSV/XLSX) into candidates using an operator-supplied column map."""
import hashlib
from .base import CANDIDATE_FIELDS, clean


def rows_to_candidates(rows: list[dict], mapping: dict) -> tuple[list[dict], list[dict]]:
    """mapping: {candidate_field: 'column'} and optional 'composition': ['col1','col2'] to join with ' + '."""
    bad = [k for k in mapping if k not in CANDIDATE_FIELDS]
    if bad:
        raise ValueError(f"unknown target fields: {bad}")
    if "name" not in mapping:
        raise ValueError("mapping must include 'name'")
    ok, failed = [], []
    for n, r in enumerate(rows, start=2):
        c = {}
        for f, col in mapping.items():
            if isinstance(col, list):
                c[f] = " + ".join(x for x in (clean(r.get(k.lower())) for k in col) if x)
            else:
                c[f] = clean(r.get(str(col).lower()))
        if not c.get("name"):
            failed.append({"row": n, "errors": ["name is empty"]})
            continue
        if not c.get("external_id"):
            c["external_id"] = hashlib.sha1("|".join([c.get("name", ""), c.get("manufacturer", ""), c.get("composition", "")]).lower().encode()).hexdigest()[:20]
        ok.append(c)
    return ok, failed
