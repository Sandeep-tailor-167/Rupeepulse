"""Advisor service: deterministic what-if answers over real data."""
from datetime import date, timedelta
from decimal import Decimal

from app.database.models import Transaction, TransactionDirection, TransactionSource, TransactionStatus
from app.services import advisor_service


def _txn(db, user, amount, category, days_ago=1):
    import uuid
    t = Transaction(
        user_id=user.id, dedupe_key=f"test-{uuid.uuid4()}",
        merchant="M", amount=Decimal(str(amount)), currency="INR",
        txn_date=date.today() - timedelta(days=days_ago),
        direction=TransactionDirection.debit, status=TransactionStatus.confirmed,
        category=category, source=TransactionSource.manual,
    )
    db.add(t)
    db.commit()
    return t


def test_empty_question(db, user):
    r = advisor_service.answer(db, user.id, "")
    assert r["source"] == "rules" and "Ask me" in r["answer"]


def test_why_spend_more(db, user):
    _txn(db, user, 500, "Food & Dining", days_ago=1)
    _txn(db, user, 200, "Transport", days_ago=40)
    r = advisor_service.answer(db, user.id, "why did I spend more this month?")
    assert "more than last month" in r["answer"].lower()
    assert r["source"] == "rules"


def test_reduce_category(db, user):
    for _ in range(2):
        _txn(db, user, 1000, "Food & Dining", days_ago=2)
    r = advisor_service.answer(db, user.id, "what if I reduce food by 20%?")
    assert "Food" in r["answer"]
    assert "20%" in r["answer"]
    assert r["delta"].startswith("+")


def test_save_every_day(db, user):
    r = advisor_service.answer(db, user.id, "what if I save ₹100 every day?")
    assert "every day" in r["answer"] or "/day" in r["answer"]
    assert "days" in r["answer"]


def test_afford_purchase(db, user):
    r = advisor_service.answer(db, user.id, "can I afford a ₹500 purchase?")
    assert "₹500" in r["answer"]
    assert r["source"] == "rules"


def test_summary_fallback(db, user):
    _txn(db, user, 300, "Shopping", days_ago=3)
    r = advisor_service.answer(db, user.id, "give me a summary")
    assert "₹300" in r["answer"]
    assert any(b["label"] == "Shopping" for b in r["breakdown"])


def test_unknown_question_falls_back(db, user, monkeypatch):
    # Granite unavailable → helpful rule-based fallback, never an exception.
    monkeypatch.setattr(
        "app.agents.granite_client.available", lambda: False)
    r = advisor_service.answer(db, user.id, "xyzzy frobnicate")
    assert r["source"] == "rules"
    assert "what if" in r["answer"].lower() or "ask" in r["answer"].lower()
