"""Advisory agent endpoint — answers natural-language questions about the
user's finances using deterministic math (rules) with a Granite fallback."""
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.connection import get_db
from app.database.models import User
from app.services import advisor_service

router = APIRouter(prefix="/advisor", tags=["advisor"])


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=500)


@router.post("/ask")
def ask(payload: AskIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return advisor_service.answer(db, user.id, payload.question)
