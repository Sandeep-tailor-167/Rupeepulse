"""Profile summary endpoint for the dashboard."""
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.connection import get_db
from app.database.models import User
from app.schemas import ProfileSummaryOut
from app.services.profile_service import profile_summary

router = APIRouter(prefix="/profile", tags=["profile"])


@router.get("/summary", response_model=ProfileSummaryOut)
def summary(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    data = profile_summary(db, user.id)
    data["profile_status"] = user.profile_status
    return data
