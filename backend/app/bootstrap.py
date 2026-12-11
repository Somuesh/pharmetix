"""Production first-run setup (no demo data):  ADMIN_EMAIL=... ADMIN_PASSWORD=... python -m app.bootstrap
Creates the three plans (placeholder prices: edit them in Platform Admin -> Plans) and one platform-admin account. Idempotent."""
import os, sys
from decimal import Decimal as D
from sqlalchemy.orm import Session
from .models import Plan, User
from .security import hash_password

BASE = {"billing": True, "inventory": True, "reports": True}
PRO = {**BASE, "purchase": True, "patients": True, "accounting": True, "alternatives": True}
PLANS = [("starter", "Starter", 999, 1, BASE), ("professional", "Professional", 2499, 1, PRO),
         ("enterprise", "Enterprise", 7999, 25, {**PRO, "multi_branch": True, "ai": True, "api": True})]


def bootstrap(db: Session, email: str, password: str) -> dict:
    if len(password) < 10:
        raise ValueError("ADMIN_PASSWORD must be at least 10 characters")
    made = {"plans": 0, "admin": False}
    for code, name, price, br, feats in PLANS:
        if not db.query(Plan).filter_by(code=code).first():
            db.add(Plan(code=code, name=name, price_inr_month=D(price), max_branches=br, features=feats)); made["plans"] += 1
    if not db.query(User).filter_by(email=email.lower()).first():
        db.add(User(email=email.lower(), name="Platform Admin", password_hash=hash_password(password), role="platform_admin")); made["admin"] = True
    db.commit()
    return made


if __name__ == "__main__":
    from .db import SessionLocal
    e, p = os.getenv("ADMIN_EMAIL", ""), os.getenv("ADMIN_PASSWORD", "")
    if not e or not p:
        sys.exit("Set ADMIN_EMAIL and ADMIN_PASSWORD")
    with SessionLocal() as s:
        print(bootstrap(s, e, p))
