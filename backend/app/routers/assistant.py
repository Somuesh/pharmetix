from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from ..db import get_db
from ..deps import audit, branch_for, feature
from ..models import User
from ..services import assistant

router = APIRouter()


class Ask(BaseModel):
    question: str = Field(min_length=2, max_length=300)
    branch_id: int | None = None


@router.post("/assistant/ask", tags=["assistant"])
def ask(p: Ask, u: User = Depends(feature("ai")), db: Session = Depends(get_db)):
    bid = branch_for(u, db, p.branch_id)
    r = assistant.ask(db, u, bid, p.question)
    audit(db, u, "assistant.ask", "assistant", "", f"{r['intent']}: {p.question[:80]}")
    db.commit()
    return r
