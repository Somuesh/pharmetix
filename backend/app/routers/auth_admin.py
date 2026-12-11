import datetime as dt
from decimal import Decimal
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func
from sqlalchemy.orm import Session
from ..db import get_db
from ..deps import current_user, require, audit
from ..models import User, Tenant, Plan, Branch, AuditEvent
from ..security import verify_password, make_token, hash_password

router = APIRouter()
ROLES = {"owner", "branch_manager", "pharmacist", "billing", "inventory", "accountant"}


class Login(BaseModel):
    email: str
    password: str


@router.post("/auth/login", tags=["auth"])
def login(p: Login, db: Session = Depends(get_db)):
    u = db.query(User).filter(func.lower(User.email) == p.email.lower()).first()
    if not u or not u.active or not verify_password(p.password, u.password_hash):
        raise HTTPException(401, "Wrong email or password")
    return {"access_token": make_token(u.id), "token_type": "bearer", "user": me_dict(u)}


def me_dict(u: User):
    return {"id": u.id, "name": u.name, "email": u.email, "role": u.role, "tenant_id": u.tenant_id, "branch_id": u.branch_id}


@router.get("/auth/me", tags=["auth"])
def me(u: User = Depends(current_user)):
    return me_dict(u)


# ----- pharmacy workspace: users & branches -----
class NewUser(BaseModel):
    email: str
    name: str
    password: str = Field(min_length=10)
    role: str
    branch_id: int | None = None


@router.post("/users", tags=["workspace"])
def add_user(p: NewUser, u: User = Depends(require("users.write")), db: Session = Depends(get_db)):
    if p.role not in ROLES:
        raise HTTPException(422, f"role must be one of {sorted(ROLES)}")
    if p.branch_id and not db.query(Branch).filter_by(id=p.branch_id, tenant_id=u.tenant_id).first():
        raise HTTPException(404, "Branch not found")
    if db.query(User).filter(func.lower(User.email) == p.email.lower()).first():
        raise HTTPException(409, "Email already registered")
    nu = User(tenant_id=u.tenant_id, branch_id=p.branch_id, email=p.email, name=p.name, password_hash=hash_password(p.password), role=p.role)
    db.add(nu); db.flush()
    audit(db, u, "user.create", "user", nu.id, p.role)
    db.commit()
    return me_dict(nu)


class NewBranch(BaseModel):
    name: str
    address: str = ""


@router.post("/branches", tags=["workspace"])
def add_branch(p: NewBranch, u: User = Depends(require("branches.write")), db: Session = Depends(get_db)):
    t = db.get(Tenant, u.tenant_id)
    n = db.query(Branch).filter_by(tenant_id=u.tenant_id, active=True).count()
    if n >= t.plan.max_branches:
        raise HTTPException(402, f"Your plan allows {t.plan.max_branches} branch(es). Upgrade to add more.")
    b = Branch(tenant_id=u.tenant_id, name=p.name, address=p.address)
    db.add(b); db.flush()
    audit(db, u, "branch.create", "branch", b.id, p.name)
    db.commit()
    return {"id": b.id, "name": b.name}


@router.get("/branches", tags=["workspace"])
def branches(u: User = Depends(current_user), db: Session = Depends(get_db)):
    q = db.query(Branch).filter_by(tenant_id=u.tenant_id)
    if u.branch_id:
        q = q.filter_by(id=u.branch_id)
    return [{"id": b.id, "name": b.name, "address": b.address, "active": b.active} for b in q]


@router.get("/audit", tags=["workspace"])
def audit_log(limit: int = 100, u: User = Depends(require("audit.read")), db: Session = Depends(get_db)):
    rows = db.query(AuditEvent).filter_by(tenant_id=u.tenant_id).order_by(AuditEvent.id.desc()).limit(min(limit, 500))
    return [{"at": r.at.isoformat(), "user_id": r.user_id, "action": r.action, "entity": r.entity, "entity_id": r.entity_id, "detail": r.detail} for r in rows]


# ----- SaaS super-admin -----
class NewTenant(BaseModel):
    name: str
    gstin: str = ""
    drug_licence: str = ""
    address: str = ""
    plan_code: str = "starter"
    owner_email: str
    owner_name: str
    owner_password: str = Field(min_length=10)
    trial_days: int = 14


def _tenant_dict(t: Tenant):
    return {"id": t.id, "name": t.name, "status": t.status, "plan": t.plan.code, "trial_ends": t.trial_ends.isoformat() if t.trial_ends else None, "gstin": t.gstin}


@router.post("/admin/tenants", tags=["platform"])
def onboard(p: NewTenant, u: User = Depends(require("platform.admin")), db: Session = Depends(get_db)):
    plan = db.query(Plan).filter_by(code=p.plan_code, active=True).first()
    if not plan:
        raise HTTPException(404, "Plan not found")
    if db.query(User).filter(func.lower(User.email) == p.owner_email.lower()).first():
        raise HTTPException(409, "Owner email already registered")
    t = Tenant(name=p.name, gstin=p.gstin, drug_licence=p.drug_licence, address=p.address, plan_id=plan.id, status="trial",
               trial_ends=dt.date.today() + dt.timedelta(days=p.trial_days))
    db.add(t); db.flush()
    b = Branch(tenant_id=t.id, name="Main Store", address=p.address)
    db.add(b); db.flush()
    db.add(User(tenant_id=t.id, email=p.owner_email, name=p.owner_name, password_hash=hash_password(p.owner_password), role="owner"))
    audit(db, u, "tenant.onboard", "tenant", t.id, p.name)
    db.commit()
    return _tenant_dict(t)


@router.get("/admin/tenants", tags=["platform"])
def tenants(u: User = Depends(require("platform.admin")), db: Session = Depends(get_db)):
    return [_tenant_dict(t) for t in db.query(Tenant).order_by(Tenant.id)]


class Status(BaseModel):
    status: str


@router.patch("/admin/tenants/{tid}/status", tags=["platform"])
def set_status(tid: int, p: Status, u: User = Depends(require("platform.admin")), db: Session = Depends(get_db)):
    if p.status not in {"trial", "active", "suspended"}:
        raise HTTPException(422, "status must be trial, active or suspended")
    t = db.get(Tenant, tid)
    if not t:
        raise HTTPException(404, "Tenant not found")
    t.status = p.status
    audit(db, u, "tenant.status", "tenant", tid, p.status)
    db.commit()
    return _tenant_dict(t)


class PlanChange(BaseModel):
    plan_code: str


@router.post("/admin/tenants/{tid}/plan", tags=["platform"])
def change_plan(tid: int, p: PlanChange, u: User = Depends(require("platform.admin")), db: Session = Depends(get_db)):
    t, plan = db.get(Tenant, tid), db.query(Plan).filter_by(code=p.plan_code, active=True).first()
    if not t or not plan:
        raise HTTPException(404, "Tenant or plan not found")
    t.plan_id = plan.id
    db.flush(); db.refresh(t)
    audit(db, u, "tenant.plan", "tenant", tid, p.plan_code)
    db.commit()
    return _tenant_dict(t)


class PlanIn(BaseModel):
    name: str | None = None
    price_inr_month: Decimal | None = None
    max_branches: int | None = Field(default=None, ge=1)
    features: dict | None = None
    active: bool | None = None


@router.get("/admin/plans", tags=["platform"])
def plans(u: User = Depends(require("platform.admin")), db: Session = Depends(get_db)):
    return [{"code": p.code, "name": p.name, "price_inr_month": str(p.price_inr_month), "max_branches": p.max_branches, "features": p.features, "active": p.active} for p in db.query(Plan)]


@router.patch("/admin/plans/{code}", tags=["platform"])
def edit_plan(code: str, p: PlanIn, u: User = Depends(require("platform.admin")), db: Session = Depends(get_db)):
    pl = db.query(Plan).filter_by(code=code).first()
    if not pl:
        raise HTTPException(404, "Plan not found")
    for k, v in p.model_dump(exclude_none=True).items():
        setattr(pl, k, v)
    audit(db, u, "plan.edit", "plan", code, str(p.model_dump(exclude_none=True)))
    db.commit()
    return {"ok": True}


@router.get("/admin/metrics", tags=["platform"])
def metrics(u: User = Depends(require("platform.admin")), db: Session = Depends(get_db)):
    by = dict(db.query(Tenant.status, func.count()).group_by(Tenant.status).all())
    mrr = sum((t.plan.price_inr_month for t in db.query(Tenant).filter_by(status="active")), Decimal(0))
    return {"tenants_total": sum(by.values()), "by_status": by, "monthly_recurring_revenue_inr": str(mrr),
            "note": "Revenue is computed from plan prices of active tenants. No payment gateway is connected."}


@router.get("/admin/audit", tags=["platform"])
def platform_audit(u: User = Depends(require("platform.admin")), db: Session = Depends(get_db)):
    rows = db.query(AuditEvent).order_by(AuditEvent.id.desc()).limit(200)
    return [{"at": r.at.isoformat(), "tenant_id": r.tenant_id, "action": r.action, "detail": r.detail} for r in rows]
