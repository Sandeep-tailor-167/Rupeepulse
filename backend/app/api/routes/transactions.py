"""Transactions: full payment history with server-side sort/filter,
plus the one-time category correction rule."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.connection import get_db
from app.database.models import User
from app.schemas import (
    CategoryCorrectionIn,
    TransactionCreate,
    TransactionListOut,
    TransactionOut,
)
from app.realtime import events
from app.services import transaction_service
from app.services.category_service import SYSTEM_CATEGORIES, is_valid_category

router = APIRouter(prefix="/transactions", tags=["transactions"])

PRESETS = {"today", "yesterday", "this_week", "last_week", "this_month", "last_month", "this_year"}


def _resolve_range(preset: str | None, date_from: date | None, date_to: date | None):
    today = date.today()
    if preset == "today":
        return today, today
    if preset == "yesterday":
        y = today.fromordinal(today.toordinal() - 1)
        return y, y
    if preset == "this_week":
        start = today.fromordinal(today.toordinal() - today.weekday())
        return start, today
    if preset == "last_week":
        start = today.fromordinal(today.toordinal() - today.weekday() - 7)
        end = start.fromordinal(start.toordinal() + 6)
        return start, end
    if preset == "this_month":
        return today.replace(day=1), today
    if preset == "last_month":
        first = today.replace(day=1)
        end = first.fromordinal(first.toordinal() - 1)
        return end.replace(day=1), end
    if preset == "this_year":
        return today.replace(month=1, day=1), today
    return date_from, date_to


@router.get("", response_model=TransactionListOut)
def list_transactions(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    preset: str | None = Query(default=None),
    date_from: date | None = None,
    date_to: date | None = None,
    category: str | None = None,
    direction: str | None = None,
    payment_app_id: int | None = None,
    q: str | None = None,
    sort: str = Query(default="date", pattern="^(date|amount|category|merchant|type|app)$"),
    order: str = Query(default="desc", pattern="^(asc|desc)$"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    include_bills: bool = True,
):
    df, dt = _resolve_range(preset, date_from, date_to)
    items, total = transaction_service.list_transactions(
        db, user_id=user.id, date_from=df, date_to=dt, category=category,
        direction=direction, payment_app_id=payment_app_id, q=q,
        sort=sort, order=order, page=page, page_size=page_size,
        include_bills=include_bills,
    )
    return TransactionListOut(items=items, total=total, page=page, page_size=page_size)


@router.post("", response_model=TransactionOut, status_code=201)
def create_transaction(
    payload: TransactionCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.direction not in ("debit", "credit"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "direction must be debit|credit")
    if payload.category and not is_valid_category(payload.category):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unknown category")
    try:
        t = transaction_service.create_manual(
            db, user_id=user.id, merchant=payload.merchant, amount=payload.amount,
            txn_date=payload.txn_date, direction=payload.direction,
            category=payload.category, payment_app_id=payload.payment_app_id,
            description=payload.description,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    events.publish_event(user.id, "transactions_updated", {"manual": True})
    return _tx_out(t)


def _tx_out(t) -> TransactionOut:
    return TransactionOut(
        id=t.id, merchant=t.merchant, description=t.description, amount=t.amount,
        currency=t.currency, txn_date=t.txn_date, txn_time=t.txn_time,
        direction=t.direction.value, status=t.status.value, category=t.category,
        predicted_category=t.predicted_category,
        classification_source=t.classification_source, correction_used=t.correction_used,
        payment_method=t.payment_method, transaction_ref=t.transaction_ref,
        source=t.source.value,
    )


@router.get("/categories")
def categories():
    return {"categories": SYSTEM_CATEGORIES}


@router.patch("/{transaction_id}/category", response_model=TransactionOut)
def correct_category(
    transaction_id: int,
    payload: CategoryCorrectionIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if not is_valid_category(payload.category):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unknown category")
    try:
        t = transaction_service.correct_category(db, user.id, transaction_id, payload.category)
    except transaction_service.CorrectionError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    events.publish_event(user.id, "transactions_updated", {"category_corrected": transaction_id})
    return _tx_out(t)
