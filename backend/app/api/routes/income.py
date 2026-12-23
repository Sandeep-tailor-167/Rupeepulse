"""Income sources: estimated vs confirmed."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.connection import get_db
from app.database.models import IncomeFrequency, IncomeSource, User
from app.schemas import IncomeSourceIn, IncomeSourceOut, IncomeSummaryOut
from app.services.profile_service import income_summary

router = APIRouter(prefix="/income", tags=["income"])


@router.get("", response_model=IncomeSummaryOut)
def get_income(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    summary = income_summary(db, user.id)
    return IncomeSummaryOut(
        estimated_monthly_income=summary["estimated_monthly_income"],
        confirmed_monthly_income=summary["confirmed_monthly_income"],
        sources=[IncomeSourceOut.model_validate(s) for s in summary["sources"]],
    )


@router.post("", response_model=IncomeSourceOut, status_code=201)
def create_income(payload: IncomeSourceIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        freq = IncomeFrequency(payload.frequency)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "frequency must be monthly|weekly|one_time") from exc
    src = IncomeSource(
        user_id=user.id, name=payload.name, amount=payload.amount, frequency=freq,
        is_confirmed=payload.is_confirmed, expected_day=payload.expected_day,
    )
    db.add(src)
    db.commit()
    db.refresh(src)
    return src


@router.patch("/{source_id}/confirm", response_model=IncomeSourceOut)
def confirm_income(source_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    src = db.scalar(select(IncomeSource).where(IncomeSource.id == source_id, IncomeSource.user_id == user.id))
    if src is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Income source not found")
    src.is_confirmed = not src.is_confirmed
    db.commit()
    db.refresh(src)
    return src


@router.delete("/{source_id}", status_code=204)
def delete_income(source_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    src = db.scalar(select(IncomeSource).where(IncomeSource.id == source_id, IncomeSource.user_id == user.id))
    if src is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Income source not found")
    db.delete(src)
    db.commit()
    return None
