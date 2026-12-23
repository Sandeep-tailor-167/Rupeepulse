from datetime import date, timedelta
from decimal import Decimal

import pytest

from app.database.models import Transaction, TransactionDirection, TransactionSource, TransactionStatus
from app.services.transaction_service import correct_category, list_transactions, month_bounds, spending_totals


_COUNTER = [0]


def _tx(user, **kw):
    _COUNTER[0] += 1
    defaults = dict(
        user_id=user.id, dedupe_key=kw.pop("dedupe_key", f"k{_COUNTER[0]}"),
        source=TransactionSource.manual, merchant="M", amount=Decimal("100"),
        currency="INR", txn_date=date.today(), direction=TransactionDirection.debit,
        status=TransactionStatus.confirmed, category="Food",
    )
    defaults.update(kw)
    t = Transaction(**defaults)
    return t


def test_list_transactions_sorts_by_amount_asc(db, user):
    db.add_all([
        _tx(user, amount=Decimal("50"), txn_date=date.today()),
        _tx(user, amount=Decimal("500"), txn_date=date.today()),
        _tx(user, amount=Decimal("100"), txn_date=date.today()),
    ])
    db.commit()
    items, total = list_transactions(db, user_id=user.id, sort="amount", order="asc")
    assert total == 3
    assert [i["amount"] for i in items] == [Decimal("50"), Decimal("100"), Decimal("500")]


def test_list_transactions_filters_category_and_direction(db, user):
    db.add_all([
        _tx(user, category="Food", direction=TransactionDirection.debit),
        _tx(user, category="Travel", direction=TransactionDirection.debit),
        _tx(user, category="Income", direction=TransactionDirection.credit, amount=Decimal("5000")),
    ])
    db.commit()
    items, total = list_transactions(db, user_id=user.id, category="Travel")
    assert total == 1 and items[0]["category"] == "Travel"
    items, total = list_transactions(db, user_id=user.id, direction="credit")
    assert total == 1 and items[0]["amount"] == Decimal("5000")


def test_spending_totals_excludes_credits(db, user):
    db.add_all([
        _tx(user, amount=Decimal("200"), direction=TransactionDirection.debit, category="Food"),
        _tx(user, amount=Decimal("200"), direction=TransactionDirection.debit, category="Food"),
        _tx(user, amount=Decimal("9000"), direction=TransactionDirection.credit, category="Income"),
    ])
    db.commit()
    start, end = month_bounds()
    totals = spending_totals(db, user.id, start, end)
    assert totals["Food"] == Decimal("400")
    assert "Income" not in totals


def test_correction_only_today_and_once(db, user):
    t = _tx(user, txn_date=date.today(), category="Food")
    db.add(t)
    db.commit()

    t = correct_category(db, user.id, t.id, "Shopping")
    assert t.category == "Shopping" and t.correction_used and t.predicted_category == "Food"

    with pytest.raises(Exception):
        correct_category(db, user.id, t.id, "Travel")  # second correction rejected

    old = _tx(user, dedupe_key="old1", txn_date=date.today() - timedelta(days=1), category="Food")
    db.add(old)
    db.commit()
    with pytest.raises(Exception):
        correct_category(db, user.id, old.id, "Travel")  # not today → rejected
