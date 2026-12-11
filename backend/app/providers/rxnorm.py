"""NLM RxNorm (RxNav) adapter, written from the public RxNav documentation:
  GET https://rxnav.nlm.nih.gov/REST/drugs.json?name=<text>
RxNorm describes US drug products. It has no Indian brands, manufacturers or MRPs, so it is useful as an ingredient/strength
reference only. NLM asks for caching (12-24 h), <= 20 requests/second/IP, and the attribution text in RXNORM_ATTRIBUTION.
NOTE: written against the documentation; it could not be exercised against the live service from the build environment."""
import re
import httpx
from .base import BadResponse, ProviderError, RateLimited, clean

BASE = "https://rxnav.nlm.nih.gov/REST"
RXNORM_ATTRIBUTION = "This product uses publicly available data from the U.S. National Library of Medicine (NLM), National Institutes of Health, Department of Health and Human Services; NLM is not responsible for the product and does not endorse or recommend this or any other product."
_STR = re.compile(r"(?P<ing>[A-Za-z][A-Za-z0-9 \-\(\)']*?)\s+(?P<val>\d+(?:\.\d+)?)\s*(?P<unit>MG|MCG|G)\b", re.I)
_FORMS = [("extended release", "extended"), ("delayed release", "delayed")]


def parse_name(name: str) -> dict:
    brand = ""
    m = re.search(r"\[(.+?)\]\s*$", name)
    if m:
        brand, name = m.group(1), name[: m.start()].strip()
    parts = list(_STR.finditer(name))
    comp = " + ".join(f"{p['ing'].strip()} {p['val']} {p['unit'].lower()}" for p in parts)
    tail = name[parts[-1].end():].strip().lower() if parts else ""
    form = "other"
    for key, val in (("tablet", "tablet"), ("capsule", "capsule"), ("solution", "syrup"), ("suspension", "syrup"), ("injection", "injection"), ("cream", "cream"), ("ointment", "ointment")):
        if key in tail:
            form = val
            break
    route = "injectable" if "inject" in tail else "topical" if any(k in tail for k in ("topical", "cream", "ointment")) else "oral" if "oral" in tail else ""
    release = next((v for k, v in _FORMS if k in tail), "immediate")
    return {"brand": brand, "composition": comp, "dosage_form": form, "route": route, "release": release,
            "strength": f"{parts[0]['val']} {parts[0]['unit'].lower()}" if len(parts) == 1 else ""}


def search(client: httpx.Client, q: str, timeout: float) -> list[dict]:
    try:
        r = client.get(f"{BASE}/drugs.json", params={"name": q}, timeout=timeout)
    except httpx.TimeoutException as e:
        raise ProviderError("request timed out") from e
    except httpx.HTTPError as e:
        raise ProviderError(f"network error: {type(e).__name__}") from e
    if r.status_code == 429:
        raise RateLimited()
    if r.status_code >= 500:
        raise ProviderError(f"provider error {r.status_code}", r.status_code)
    if r.status_code >= 400:
        raise BadResponse(f"provider returned {r.status_code}", r.status_code)
    try:
        groups = (r.json().get("drugGroup") or {}).get("conceptGroup") or []
    except ValueError as e:
        raise BadResponse("provider did not return JSON") from e
    out = []
    for g in groups:
        if g.get("tty") not in ("SCD", "SBD"):
            continue
        for p in g.get("conceptProperties") or []:
            nm = clean(p.get("name"))
            if nm:
                out.append({"external_id": clean(p.get("rxcui")), "name": nm, "generic_name": "", "manufacturer": "", "mrp": "",
                            "description": "US RxNorm concept; no Indian pricing or manufacturer data.", **parse_name(nm)})
    return out[:25]
