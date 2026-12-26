"""Recurring payments / bills & planned expenses."""
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.connection import get_db
from app.database.models import RecurringFrequency, RecurringPayment, RecurringStatus, User
from app.schemas import RecurringPaymentIn, RecurringPaymentOut
from app.services.recurring_service import list_bills

router = APIRouter(prefix="/subscriptions", tags=["subscriptions"])

FREQS = {f.value: f for f in RecurringFrequency}
STATUSES = {s.value: s for s in RecurringStatus}


@router.get("", response_model=list[RecurringPaymentOut])
def list_bills_route(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    status_filter: str | None = Query(default=None, alias="status"),
):
    if status_filter and status_filter not in STATUSES:
        from fastapi import HTTPException
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid status")
    return list_bills(db, user.id, status=status_filter)


@router.post("", response_model=RecurringPaymentOut, status_code=201)
def create_bill(payload: RecurringPaymentIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    try:
        freq = FREQS.get(payload.frequency, RecurringFrequency.monthly)
        st = STATUSES.get(payload.status or "confirmed", RecurringStatus.confirmed)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invalid frequency/status") from exc
    rp = RecurringPayment(
        user_id=user.id, name=payload.name, amount=payload.amount, frequency=freq,
        category=payload.category, due_day=payload.due_day, next_due_date=payload.next_due_date,
        status=st, is_planned_expense=payload.is_planned_expense,
        detection_source="manual",
    )
    db.add(rp)
    db.commit()
    db.refresh(rp)
    return rp


@router.patch("/{bill_id}", response_model=RecurringPaymentOut)
def update_bill(bill_id: int, payload: RecurringPaymentIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rp = db.scalar(select(RecurringPayment).where(RecurringPayment.id == bill_id, RecurringPayment.user_id == user.id))
    if rp is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bill not found")
    rp.name = payload.name
    rp.amount = payload.amount
    rp.frequency = FREQS.get(payload.frequency, rp.frequency)
    rp.category = payload.category
    rp.due_day = payload.due_day
    rp.next_due_date = payload.next_due_date
    if payload.status:
        rp.status = STATUSES.get(payload.status, rp.status)
    rp.is_planned_expense = payload.is_planned_expense
    db.commit()
    db.refresh(rp)
    return rp


@router.delete("/{bill_id}", status_code=204)
def delete_bill(bill_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rp = db.scalar(select(RecurringPayment).where(RecurringPayment.id == bill_id, RecurringPayment.user_id == user.id))
    if rp is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bill not found")
    db.delete(rp)
    db.commit()
    return None


@router.post("/detect")
def detect_bills(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Manually trigger recurring-payment detection over synced transactions."""
    from app.services.recurring_detection import detect_recurring
    return detect_recurring(db, user.id)


@router.post("/{bill_id}/confirm", response_model=RecurringPaymentOut)
def confirm_bill(bill_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rp = db.scalar(select(RecurringPayment).where(RecurringPayment.id == bill_id, RecurringPayment.user_id == user.id))
    if rp is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bill not found")
    rp.status = RecurringStatus.confirmed
    db.commit()
    db.refresh(rp)
    return rp
