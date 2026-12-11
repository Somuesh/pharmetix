"""Scheduled provider sync:  python -m app.sync [--loop HOURS]

Stages new external candidates for every enabled provider that has sync_terms. Nothing enters the master catalogue: candidates wait for
human verification. One provider or tenant failing never stops the rest."""
import sys, time, logging
from .db import SessionLocal
from .models import ProviderConfig, Tenant
from .services.provider_service import sync_provider

log = logging.getLogger("pharmetix.sync")


def run_once() -> dict:
    out = {"providers": 0, "new": 0, "failed": 0}
    with SessionLocal() as db:
        for cfg in db.query(ProviderConfig).filter(ProviderConfig.enabled == True).all():  # noqa: E712
            t = db.get(Tenant, cfg.tenant_id)
            if not cfg.sync_terms or t.status == "suspended" or not t.plan.features.get("api"):
                continue
            out["providers"] += 1
            try:
                r = sync_provider(db, cfg)
                out["new"] += r.get("new", 0)
                out["failed"] += len(r.get("terms_failed", []))
            except Exception as e:  # keep going
                db.rollback(); out["failed"] += 1
                log.warning("sync failed for provider %s: %s", cfg.id, type(e).__name__)
    return out


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    hours = float(sys.argv[sys.argv.index("--loop") + 1]) if "--loop" in sys.argv else 0
    while True:
        print(run_once(), flush=True)
        if not hours:
            break
        time.sleep(hours * 3600)
