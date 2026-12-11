"""Caching, retry with backoff, rate-limit handling, circuit breaker, request logging and health tracking."""
import datetime as dt, hashlib, random, time
from sqlalchemy.orm import Session
from ..models import ProviderCache, ProviderConfig, ProviderLog
from .base import AuthError, ProviderError, ProviderUnavailable, RateLimited

MAX_ATTEMPTS = 3
BASE_BACKOFF = 0.5
FAILURES_TO_OPEN = 3
CIRCUIT_COOLDOWN = dt.timedelta(minutes=5)


def _sleep(s):
    time.sleep(s)


def now():
    return dt.datetime.now(dt.timezone.utc)


def _aware(d):
    return d if d is None or d.tzinfo else d.replace(tzinfo=dt.timezone.utc)


def redact(msg: str, secrets: list[str]) -> str:
    for s in secrets:
        if s:
            msg = msg.replace(s, "***")
    return msg[:200]


def _log(db, cfg, op, q, outcome, ms=0, status=None, error=""):
    db.add(ProviderLog(tenant_id=cfg.tenant_id, provider_id=cfg.id, op=op, query=q[:80], outcome=outcome, http_status=status, ms=ms, error=error))


def cache_key(cfg_id: int, op: str, q: str) -> str:
    return hashlib.sha256(f"{cfg_id}|{op}|{q.strip().lower()}".encode()).hexdigest()


def cached_search(db: Session, cfg: ProviderConfig, q: str, fetch, *, secrets=(), force_refresh=False, sleep=None, op="search"):
    sleep = sleep or _sleep
    """Returns (results, meta). fetch() -> list[dict] performs one real call. Never raises for provider trouble when stale data exists."""
    key = cache_key(cfg.id, op, q)
    row = db.query(ProviderCache).filter_by(provider_id=cfg.id, cache_key=key).first()
    if row and not force_refresh and _aware(row.expires_at) > now():
        _log(db, cfg, op, q, "cache_hit")
        return row.payload, {"cached": True, "stale": False}
    if _aware(cfg.circuit_open_until) and _aware(cfg.circuit_open_until) > now():
        _log(db, cfg, op, q, "circuit_open")
        if row:
            return row.payload, {"cached": True, "stale": True, "warning": "provider unavailable; showing older cached results"}
        raise ProviderUnavailable("provider is temporarily unavailable (circuit open)")
    last: Exception | None = None
    for attempt in range(1, MAX_ATTEMPTS + 1):
        t0 = time.monotonic()
        try:
            res = fetch()
        except ProviderError as e:
            last = e
            ms = int((time.monotonic() - t0) * 1000)
            msg = redact(str(e), list(secrets))
            outcome = "rate_limited" if isinstance(e, RateLimited) else "error"
            _log(db, cfg, op, q, outcome, ms, e.http_status, msg)
            if not e.retryable or attempt == MAX_ATTEMPTS:
                break
            wait = min(e.retry_after, 30) if isinstance(e, RateLimited) and e.retry_after else BASE_BACKOFF * 2 ** (attempt - 1) + random.uniform(0, 0.1)
            sleep(wait)
            continue
        ms = int((time.monotonic() - t0) * 1000)
        _log(db, cfg, op, q, "ok", ms, 200)
        cfg.consecutive_failures, cfg.circuit_open_until, cfg.last_error, cfg.last_ok_at, cfg.status = 0, None, "", now(), "healthy"
        exp = now() + dt.timedelta(hours=cfg.cache_ttl_h)
        if row:
            row.payload, row.expires_at = res, exp
        else:
            db.add(ProviderCache(tenant_id=cfg.tenant_id, provider_id=cfg.id, cache_key=key, payload=res, expires_at=exp))
        db.flush()
        return res, {"cached": False, "stale": False}
    cfg.last_error = redact(str(last), list(secrets))
    if isinstance(last, AuthError):
        cfg.status = "degraded"
    else:
        cfg.consecutive_failures += 1
        if cfg.consecutive_failures >= FAILURES_TO_OPEN:
            cfg.circuit_open_until, cfg.status = now() + CIRCUIT_COOLDOWN, "circuit_open"
        else:
            cfg.status = "degraded"
    db.flush()
    if row:
        return row.payload, {"cached": True, "stale": True, "warning": f"provider failed ({cfg.last_error}); showing older cached results"}
    raise last
