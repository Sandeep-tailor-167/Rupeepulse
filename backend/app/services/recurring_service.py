"""Detect recurring payments from transaction history.

Groups debit transactions by normalized merchant; a merchant seen >=3 times
with similar amounts at roughly regular intervals becomes a candidate bill.
"""
import re
from collections import defaultdict
from datetime import datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import RecurringPayment, Transaction

_SKIP_CATS = {"Income", "Transfers"}

# Merchants whose names strongly suggest a bill/subscription — detected even
# when amounts vary (utilities, fees, premiums often change month to month).
_BILL_HINTS = re.compile(
    r"\b(rent|premium|electricity|electric|bill|subscription|emi|insurance|lic|"
    r"fee|fees|college|school|university|tuition|hostel|wifi|broadband|dth|"
    r"loan|sip|netflix|spotify|prime|hotstar|youtube|gym|membership)\b"
)


def _norm_merchant(name: str | None) -> str:
    if not name:
        return ""
    n = name.lower()
    n = re.sub(r"\b(pos|pg|upi|neft|imps|rtgs|txn|payment|paid|debit|credit)\b", "", n)
    n = re.sub(r"[^a-z0-9 ]", "", n)
    return re.sub(r"\s+", " ", n).strip()


def detect_recurring(db: Session, user_id: int) -> int:
    """Create candidate recurring_payments. Returns number of new candidates."""
    txns = db.scalars(
        select(Transaction).where(
            Transaction.user_id == user_id,
            Transaction.direction == "debit",
            Transaction.status == "success",
        )
    ).all()

    groups: dict[str, list[Transaction]] = defaultdict(list)
    for t in txns:
        key = _norm_merchant(t.merchant or t.counterparty)
        if not key or len(key) < 3:
            continue
        groups[key].append(t)

    created = 0
    for key, items in groups.items():
        # Candidates only need 2 sightings — user confirms before it becomes a bill.
        if len(items) < 2:
            continue
        amounts = [float(t.amount) for t in items]
        avg = sum(amounts) / len(amounts)
        # amounts must be roughly consistent (generous — candidates are user-confirmed)
        if max(amounts) - min(amounts) > avg * 0.6:
            continue
        dates = sorted(t.txn_at for t in items if t.txn_at)
        if len(dates) < 2:
            continue
        gaps = [(dates[i + 1] - dates[i]).days for i in range(len(dates) - 1)]
        avg_gap = sum(gaps) / len(gaps)
        if len(dates) >= 3:
            # regular if most gaps within ±10 days of average
            regular = sum(1 for g in gaps if abs(g - avg_gap) <= 10) / len(gaps)
            if not (5 <= avg_gap <= 45 and regular >= 0.5):
                continue
        elif not (5 <= avg_gap <= 45):
            continue

        merchant = max(items, key=lambda t: len(t.merchant or "")).merchant or key.title()
        # skip if already tracked (confirmed or candidate with same merchant+amount)
        exists = db.scalar(
            select(RecurringPayment.id).where(
                RecurringPayment.user_id == user_id,
                RecurringPayment.merchant == merchant,
            ).limit(1)
        )
        if exists:
            continue

        freq = "weekly" if avg_gap <= 10 else ("monthly" if avg_gap <= 45 else "yearly")
        db.add(RecurringPayment(
            user_id=user_id,
            merchant=merchant,
            amount=round(avg, 2),
            frequency=freq,
            category=items[-1].category if items[-1].category not in _SKIP_CATS else "Bills",
            next_due=dates[-1] + timedelta(days=int(avg_gap)),
            is_confirmed=False,
            occurrences=len(items),
        ))
        created += 1

    # Second pass: bill-like merchant names seen repeatedly, regardless of
    # amount variance. Amount = median; these stay unconfirmed candidates.
    for key, items in groups.items():
        if len(items) < 3 or not _BILL_HINTS.search(key):
            continue
        merchant = max(items, key=lambda t: len(t.merchant or "")).merchant or key.title()
        exists = db.scalar(
            select(RecurringPayment.id).where(
                RecurringPayment.user_id == user_id,
                RecurringPayment.merchant == merchant,
            ).limit(1)
        )
        if exists:
            continue
        amounts = sorted(float(t.amount) for t in items)
        median_amt = amounts[len(amounts) // 2]
        dates = sorted(t.txn_at for t in items if t.txn_at)
        if len(dates) < 2:
            continue
        gaps = sorted((dates[i + 1] - dates[i]).days for i in range(len(dates) - 1))
        avg_gap = sum(gaps) / len(gaps)
        freq = "weekly" if avg_gap <= 10 else ("monthly" if avg_gap <= 45 else "yearly")
        db.add(RecurringPayment(
            user_id=user_id,
            merchant=merchant,
            amount=round(median_amt, 2),
            frequency=freq,
            category=items[-1].category if items[-1].category not in _SKIP_CATS else "Bills",
            next_due=dates[-1] + timedelta(days=int(avg_gap)),
            is_confirmed=False,
            occurrences=len(items),
        ))
        created += 1
    db.commit()
    return created
