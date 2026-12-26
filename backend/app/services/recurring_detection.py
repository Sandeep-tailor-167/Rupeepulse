"""Recurring-payment detection: finds repeated same-merchant/same-amount
debits in synced transactions and proposes them as bill candidates.

Runs after each Gmail sync. Only creates RecurringPayment rows with
status='candidate' — the user confirms them in Profile → Bills.
Detected payments are linked back to their transactions via
recurring_payment_id so they show the Recurring/Bill tag.
"""
import re
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import (
    RecurringFrequency,
    RecurringPayment,
    RecurringStatus,
    Transaction,
    TransactionDirection,
    TransactionSource,
)

MIN_OCCURRENCES = 2          # need at least 2 sightings to call it recurring
MIN_HISTORY_DAYS = 14        # and a span of at least ~2 weeks
MAX_GAP_TOLERANCE_DAYS = 4   # interval jitter allowed when matching cadence


def _norm_merchant(name: str | None) -> str:
    if not name:
        return ""
    n = re.sub(r"[^a-z0-9 ]", "", name.lower())
    return re.sub(r"\s+", " ", n).strip()


def _infer_frequency(dates: list[date]) -> tuple[RecurringFrequency | None, int | None]:
    """Return (frequency, due_day) from sorted occurrence dates."""
    if len(dates) < MIN_OCCURRENCES:
        return None, None
    dates = sorted(dates)
    gaps = [(dates[i + 1] - dates[i]).days for i in range(len(dates) - 1)]
    avg_gap = sum(gaps) / len(gaps)

    def consistent(target: float, tol: float) -> bool:
        return all(abs(g - target) <= tol for g in gaps)

    if consistent(7, MAX_GAP_TOLERANCE_DAYS):
        freq = RecurringFrequency.weekly
    elif consistent(30.4, MAX_GAP_TOLERANCE_DAYS * 3):
        freq = RecurringFrequency.monthly
    elif consistent(91, MAX_GAP_TOLERANCE_DAYS * 6):
        freq = RecurringFrequency.quarterly
    elif consistent(365, MAX_GAP_TOLERANCE_DAYS * 10):
        freq = RecurringFrequency.yearly
    else:
        return None, None

    # Due day = most common day-of-month (or weekday for weekly).
    if freq == RecurringFrequency.weekly:
        from collections import Counter
        dow = Counter(d.weekday() for d in dates).most_common(1)[0][0]
        return freq, dow  # caller maps weekday → day-of-month? keep due_day=None
    from collections import Counter
    dom = Counter(d.day for d in dates).most_common(1)[0][0]
    return freq, dom


def _next_due(freq: RecurringFrequency, due_day: int | None, today: date | None = None) -> date | None:
    today = today or date.today()
    if freq == RecurringFrequency.weekly:
        return today + timedelta(days=7)
    if due_day is None:
        return today + timedelta(days=30)
    if freq == RecurringFrequency.monthly:
        # next occurrence of due_day
        for m_off in (0, 1):
            y = today.year + (today.month - 1 + m_off) // 12
            m = (today.month - 1 + m_off) % 12 + 1
            import calendar
            d = min(due_day, calendar.monthrange(y, m)[1])
            cand = date(y, m, d)
            if cand >= today:
                return cand
    if freq == RecurringFrequency.quarterly:
        for q in range(4):
            m = ((today.month - 1) // 3) * 3 + q * 3 + 1
            y = today.year + (m - 1) // 12
            m = (m - 1) % 12 + 1
            import calendar
            d = min(due_day or 1, calendar.monthrange(y, m)[1])
            cand = date(y, m, d)
            if cand >= today:
                return cand
    if freq == RecurringFrequency.yearly:
        import calendar
        y = today.year if today.month < 12 or (due_day or 31) >= today.day else today.year + 1
        d = min(due_day or 1, calendar.monthrange(y, 12)[1])
        cand = date(y, 12, d)
        return cand if cand >= today else date(y + 1, 12, d)
    return None


def detect_recurring(db: Session, user_id: int) -> dict:
    """Scan gmail-sourced debit transactions; create candidate bills and
    link matching transactions. Idempotent — safe to run after every sync."""
    txns = list(db.scalars(
        select(Transaction).where(
            Transaction.user_id == user_id,
            Transaction.direction == TransactionDirection.debit,
            Transaction.source == TransactionSource.gmail,
            Transaction.status != "reversed",
        ).order_by(Transaction.txn_date)
    ).all())

    # Group by normalized merchant + amount (±1₹ tolerance via rounding).
    groups: dict[tuple[str, str], list[Transaction]] = defaultdict(list)
    for t in txns:
        merchant = _norm_merchant(t.merchant or t.description)
        if not merchant:
            continue
        key = (merchant, str(Decimal(str(t.amount)).quantize(Decimal("1"))))
        groups[key].append(t)

    existing = {
        (_norm_merchant(r.name), str(Decimal(str(r.amount)).quantize(Decimal("1"))))
        for r in db.scalars(select(RecurringPayment).where(
            RecurringPayment.user_id == user_id,
            RecurringPayment.status != RecurringStatus.inactive,
        )).all()
    }

    created = linked = 0
    for (merchant, amount_str), items in groups.items():
        if len(items) < MIN_OCCURRENCES:
            continue
        dates = [t.txn_date for t in items]
        if (max(dates) - min(dates)).days < MIN_HISTORY_DAYS:
            continue
        freq, due_day = _infer_frequency(dates)
        if freq is None:
            continue

        amount = Decimal(amount_str)
        display_name = items[-1].merchant or merchant.title()

        # Update an existing candidate/confirmed bill of same name+amount,
        # else create a new candidate.
        rp = db.scalar(select(RecurringPayment).where(
            RecurringPayment.user_id == user_id,
            RecurringPayment.name == display_name,
            RecurringPayment.amount == amount,
        ).limit(1))
        if rp is None and (merchant, amount_str) not in existing:
            rp = RecurringPayment(
                user_id=user_id,
                name=display_name,
                amount=amount,
                frequency=freq,
                category=items[-1].category or "Bills",
                due_day=due_day if freq != RecurringFrequency.weekly else None,
                next_due_date=_next_due(freq, due_day),
                status=RecurringStatus.candidate,
                detection_source="gmail",
            )
            db.add(rp)
            db.flush()
            created += 1
        elif rp is not None:
            # Refresh schedule fields but don't resurrect inactive bills.
            if rp.status != RecurringStatus.inactive:
                rp.next_due_date = _next_due(rp.frequency, rp.due_day) or rp.next_due_date

        # Link transactions that aren't already tied to a recurring payment.
        for t in items:
            if t.recurring_payment_id is None:
                t.recurring_payment_id = rp.id
                linked += 1

    db.commit()
    return {"created": created, "linked": linked, "groups_scanned": len(groups)}
