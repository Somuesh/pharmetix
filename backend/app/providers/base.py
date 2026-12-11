"""Provider adapter contract. An adapter turns one external service into normalised candidate dicts.
Adapters never write to the catalogue; results go to staging and need manual verification."""
from __future__ import annotations
import ipaddress, re
from urllib.parse import urlparse

CANDIDATE_FIELDS = ["external_id", "name", "brand", "generic_name", "composition", "strength", "dosage_form", "route", "release",
                    "manufacturer", "pack_size", "mrp", "image_url", "description", "rx_class", "hsn", "gst_pct", "barcode"]


class ProviderError(Exception):
    retryable = True
    http_status: int | None = None

    def __init__(self, msg: str, http_status: int | None = None):
        super().__init__(msg)
        self.http_status = http_status


class AuthError(ProviderError):
    retryable = False


class RateLimited(ProviderError):
    def __init__(self, msg="rate limited", retry_after: float | None = None):
        super().__init__(msg, 429)
        self.retry_after = retry_after


class BadResponse(ProviderError):
    retryable = False


class ProviderUnavailable(ProviderError):
    """Circuit breaker is open or the provider is not configured."""
    retryable = False


def dotted(obj, path: str):
    """Read 'a.b.0.c' from nested dict/list. Missing -> None."""
    if path in ("", None):
        return obj
    cur = obj
    for part in str(path).split("."):
        if isinstance(cur, dict):
            cur = cur.get(part)
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return None
        if cur is None:
            return None
    return cur


def clean(v):
    if v is None:
        return ""
    return re.sub(r"\s+", " ", str(v)).strip()


def validate_base_url(url: str) -> str | None:
    """Return an error message, or None if acceptable. HTTPS only; no local/private targets (SSRF guard)."""
    u = urlparse(url or "")
    if u.scheme != "https" or not u.hostname:
        return "base_url must be an https:// URL"
    host = u.hostname.lower()
    if host in ("localhost",) or host.endswith((".local", ".internal", ".localhost")):
        return "base_url must not point to a local or internal host"
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            return "base_url must not be a private IP address"
    except ValueError:
        pass
    return None
