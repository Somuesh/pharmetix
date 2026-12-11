import datetime as dt
from fastapi import HTTPException
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from ..models import Batch, StockMovement


def stock_map(db: Session, tenant_id: int, branch_id: int | None = None, batch_ids=None) -> dict[int, int]:
    q = select(StockMovement.batch_id, func.coalesce(func.sum(StockMovement.qty_delta), 0)).where(StockMovement.tenant_id == tenant_id)
    if branch_id:
        q = q.where(StockMovement.branch_id == branch_id)
    if batch_ids is not None:
        q = q.where(StockMovement.batch_id.in_(list(batch_ids)))
    return {b: int(s) for b, s in db.execute(q.group_by(StockMovement.batch_id))}


def lock_batch(db: Session, tenant_id: int, batch_id: int) -> Batch:
    b = db.execute(select(Batch).where(Batch.id == batch_id, Batch.tenant_id == tenant_id).with_for_update()).scalar_one_or_none()
    if not b:
        raise HTTPException(404, f"Batch {batch_id} not found")
    return b


def on_hand(db: Session, tenant_id: int, batch_id: int) -> int:
    return stock_map(db, tenant_id, batch_ids=[batch_id]).get(batch_id, 0)


def move(db: Session, *, tenant_id: int, batch: Batch, qty: int, reason: str, ref_type="", ref_id=None, note="", user_id=None) -> StockMovement:
    """The only way stock changes. Refuses to take a batch below zero."""
    if qty == 0:
        raise HTTPException(422, "Quantity must not be zero")
    if qty < 0 and on_hand(db, tenant_id, batch.id) + qty < 0:
        raise HTTPException(409, f"Not enough stock in batch {batch.batch_no}")
    m = StockMovement(tenant_id=tenant_id, branch_id=batch.branch_id, batch_id=batch.id, medicine_id=batch.medicine_id,
                      qty_delta=qty, reason=reason, ref_type=ref_type, ref_id=ref_id, note=note, user_id=user_id)
    db.add(m)
    db.flush()
    return m


def is_expired(b: Batch, today: dt.date | None = None) -> bool:
    return b.expiry_date < (today or dt.date.today())
