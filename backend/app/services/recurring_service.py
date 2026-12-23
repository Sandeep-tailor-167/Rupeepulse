"""Recurring payments / bills service."""
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import RecurringPayment, RecurringStatus
from app.services.transaction_service import month_bounds


def list_bills(db: Session, user_id: int, status: str | None = None) -> list[RecurringPayment]:
    stmt = select(RecurringPayment).where(RecurringPayment.user_id == user_id)
    if status:
        stmt = stmt.where(RecurringPayment.status == RecurringStatus(status))
    rows = list(db.scalars(stmt).all())
    # None due-dates sort last; portable across MySQL/SQLite.
    rows.sort(key=lambda r: (r.next_due_date is None, r.next_due_date or date.min, r.name))
    return rows


def upcoming_bills(db: Session, user_id: int, days: int = 45) -> list[RecurringPayment]:
    today = date.today()
    horizon = today + timedelta(days=days)
    return [
        rp for rp in list_bills(db, user_id)
        if rp.status == RecurringStatus.confirmed
        and rp.next_due_date is not None
        and today <= rp.next_due_date <= horizon
    ]


def month_bills_total(db: Session, user_id: int, d: date | None = None) -> dict[str, float]:
    """Total confirmed recurring amount falling due within the current month."""
    start, end = month_bounds(d)
    total = 0.0
    for rp in list_bills(db, user_id):
        if rp.status != RecurringStatus.confirmed:
            continue
        if rp.next_due_date and start <= rp.next_due_date <= end:
            total += float(rp.amount)
    return {"total": total}
