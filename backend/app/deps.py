import datetime as dt
from fastapi import Depends, HTTPException, Header, Request
from sqlalchemy.orm import Session
from .db import get_db
from .models import User, Branch, Tenant, AuditEvent
from .security import read_token

PERMS = {
    "owner": {"*", "subscription.read"},
    "branch_manager": {"*"},
    "pharmacist": {"providers.verify", "medicine.read", "inventory.read", "sales.create", "sales.return", "safety.review",
                   "customer.read", "customer.write", "alternatives.read", "dashboard.read"},
    "billing": {"medicine.read", "inventory.read", "sales.create", "customer.read", "customer.write", "alternatives.read"},
    "inventory": {"providers.verify", "medicine.read", "medicine.write", "inventory.read", "inventory.write", "purchase.read",
                  "purchase.write", "import.write", "alternatives.read", "supplier.write", "dashboard.read"},
    "accountant": {"finance.read", "finance.write", "dashboard.read", "purchase.read", "reports.read"},
    "platform_admin": {"platform.admin"},
}
REVIEW_ROLES = {"owner", "branch_manager", "pharmacist"}


def has(user: User, perm: str) -> bool:
    p = PERMS.get(user.role, set())
    if perm.startswith("platform."):  # the wildcard never grants platform powers to pharmacy roles
        return perm in p
    return "*" in p or perm in p


def current_user(request: Request, authorization: str = Header(default=""), db: Session = Depends(get_db)) -> User:
    tok = authorization.removeprefix("Bearer ").strip()
    uid = read_token(tok) if tok else None
    user = db.get(User, uid) if uid else None
    if not user or not user.active:
        raise HTTPException(401, "Not authenticated")
    if user.tenant_id:
        t = db.get(Tenant, user.tenant_id)
        if not t or t.status == "suspended":
            raise HTTPException(403, "This pharmacy account is suspended")
        if t.status == "trial" and t.trial_ends and t.trial_ends < dt.date.today() and not request.url.path.startswith("/api/subscription") and request.url.path != "/api/auth/me":
            raise HTTPException(402, "Your trial has ended. Ask your owner to choose a plan under Subscription.")
    return user


def feature(name: str):
    """Plan feature gate. Plans are configurable in the platform admin panel."""
    def dep(user: User = Depends(current_user), db: Session = Depends(get_db)) -> User:
        if user.tenant_id:
            t = db.get(Tenant, user.tenant_id)
            if not t.plan.features.get(name):
                raise HTTPException(403, f"Your {t.plan.name} plan does not include '{name}'. Upgrade under Subscription.")
        return user
    return dep


def require(perm: str):
    def dep(user: User = Depends(current_user)) -> User:
        if not has(user, perm):
            raise HTTPException(403, f"Missing permission: {perm}")
        return user
    return dep


def branch_for(user: User, db: Session, branch_id: int | None) -> int:
    """Resolve the branch a request acts on, enforcing tenant and branch scope."""
    if user.tenant_id is None:
        raise HTTPException(403, "Platform users have no pharmacy workspace")
    bid = user.branch_id or branch_id
    if user.branch_id and branch_id and branch_id != user.branch_id:
        raise HTTPException(403, "You are limited to your own branch")
    if not bid:
        b = db.query(Branch).filter_by(tenant_id=user.tenant_id, active=True).order_by(Branch.id).first()
        bid = b.id if b else None
    b = db.get(Branch, bid) if bid else None
    if not b or b.tenant_id != user.tenant_id:
        raise HTTPException(404, "Branch not found")
    return b.id


def audit(db: Session, user: User | None, action: str, entity: str = "", entity_id="", detail: str = ""):
    db.add(AuditEvent(tenant_id=user.tenant_id if user else None, user_id=user.id if user else None,
                      action=action, entity=entity, entity_id=str(entity_id), detail=detail))
