"""Tests for recurring-payment auto-detection (Phase 3)."""
from datetime import date, timedelta
from decimal import Decimal

from app.database.models import (
    RecurringPayment,
    RecurringStatus,
    Transaction,
    TransactionDirection,
    TransactionSource,
)
from app.services.recurring_detection import detect_recurring


def _txn(user_id, merchant, amount, d, app=None):
    return Transaction(
        user_id=user_id, dedupe_key=f"gmail:t{user_id}{merchant}{d}{amount}",
        source=TransactionSource.gmail, merchant=merchant,
        amount=Decimal(str(amount)), currency="INR", txn_date=d,
        direction=TransactionDirection.debit, status="confirmed",
        category="Entertainment", payment_method=app,
    )


def test_detects_monthly_recurring(db, user):
    base = date.today() - timedelta(days=65)
    for i in range(3):
        db.add(_txn(user.id, "Netflix", 649, base + timedelta(days=30 * i)))
    db.commit()

    result = detect_recurring(db, user.id)
    assert result["created"] == 1
    assert result["linked"] == 3

    bills = db.query(RecurringPayment).filter_by(user_id=user.id).all()
    assert len(bills) == 1
    b = bills[0]
    assert b.status == RecurringStatus.candidate
    assert b.detection_source == "gmail"
    assert b.next_due_date is not None

    # Transactions got linked → they will show the Bill tag.
    linked = db.query(Transaction).filter(
        Transaction.user_id == user.id,
        Transaction.recurring_payment_id == b.id).count()
    assert linked == 3


def test_no_detection_for_one_off(db, user):
    db.add(_txn(user.id, "Random Store", 500, date.today() - timedelta(days=3)))
    db.commit()
    result = detect_recurring(db, user.id)
    assert result["created"] == 0
    assert db.query(RecurringPayment).count() == 0


def test_idempotent(db, user):
    base = date.today() - timedelta(days=65)
    for i in range(3):
        db.add(_txn(user.id, "Spotify", 119, base + timedelta(days=30 * i)))
    db.commit()
    detect_recurring(db, user.id)
    second = detect_recurring(db, user.id)
    assert second["created"] == 0
    assert db.query(RecurringPayment).count() == 1


def test_ignores_credits(db, user):
    base = date.today() - timedelta(days=65)
    for i in range(3):
        t = _txn(user.id, "Salary Credit", 50000, base + timedelta(days=30 * i))
        t.direction = TransactionDirection.credit
        db.add(t)
    db.commit()
    result = detect_recurring(db, user.id)
    assert result["created"] == 0
