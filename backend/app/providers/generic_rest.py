"""Configurable REST adapter. It assumes NOTHING about a vendor's API: the operator supplies the search path, query
parameter, results path and field mapping from the vendor's own documentation."""
import httpx
from .base import (AuthError, BadResponse, ProviderError, RateLimited, CANDIDATE_FIELDS, clean, dotted, validate_base_url)

REQUIRED = ["search_path", "query_param", "results_path", "field_map"]


def validate_settings(base_url: str, s: dict) -> list[str]:
    errs = []
    e = validate_base_url(base_url)
    if e:
        errs.append(e)
    for k in REQUIRED:
        if k not in s or (k != "results_path" and not s[k]):
            errs.append(f"settings.{k} is required (take it from the provider's documentation)")
    fm = s.get("field_map") or {}
    if isinstance(fm, dict):
        if "name" not in fm:
            errs.append("settings.field_map must map 'name'")
        bad = [k for k in fm if k not in CANDIDATE_FIELDS]
        if bad:
            errs.append(f"settings.field_map has unknown target fields: {bad}")
    else:
        errs.append("settings.field_map must be an object")
    if s.get("search_path") and not str(s["search_path"]).startswith("/"):
        errs.append("settings.search_path must start with '/'")
    return errs


def search(client: httpx.Client, base_url: str, api_key: str, s: dict, q: str, timeout: float) -> list[dict]:
    headers = {"Accept": "application/json"}
    if api_key:
        headers[s.get("key_header", "X-API-Key")] = f"{s.get('key_prefix', '')}{api_key}"
    params = {**(s.get("extra_params") or {}), s["query_param"]: q}
    try:
        r = client.get(base_url.rstrip("/") + s["search_path"], params=params, headers=headers, timeout=timeout)
    except httpx.TimeoutException as e:
        raise ProviderError("request timed out") from e
    except httpx.HTTPError as e:
        raise ProviderError(f"network error: {type(e).__name__}") from e
    if r.status_code in (401, 403):
        raise AuthError("provider rejected the API key", r.status_code)
    if r.status_code == 429:
        ra = r.headers.get("Retry-After")
        raise RateLimited(retry_after=float(ra) if ra and ra.replace(".", "", 1).isdigit() else None)
    if r.status_code >= 500:
        raise ProviderError(f"provider error {r.status_code}", r.status_code)
    if r.status_code >= 400:
        raise BadResponse(f"provider returned {r.status_code}", r.status_code)
    try:
        body = r.json()
    except ValueError as e:
        raise BadResponse("provider did not return JSON") from e
    items = dotted(body, s["results_path"])
    if items is None:
        return []
    if not isinstance(items, list):
        raise BadResponse("results_path did not point to a list")
    out = []
    for it in items[: int(s.get("max_results", 25))]:
        c = {f: clean(dotted(it, path)) for f, path in s["field_map"].items()}
        if c.get("name"):
            out.append(c)
    return out
