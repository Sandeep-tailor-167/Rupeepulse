"""Budget engine: deterministic spending-vs-budget math (paise-safe Decimals)."""
import calendar
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import Budget, RecurringPayment, SavingsGoal
from app.services.transaction_service import month_bounds, spending_totals


def category_spending(db: Session, user_id: int, d: date | None = None) -> dict[str, Decimal]:
    start, end = month_bounds(d)
    return spending_totals(db, user_id, start, end)


def budgets_for_month(db: Session, user_id: int, d: date | None = None) -> dict[str, Decimal]:
    rows = db.scalars(
        select(Budget).where(Budget.user_id == user_id, Budget.period == "monthly")
    ).all()
    return {b.category: b.amount for b in rows}


def rollover_allocations(spent: dict[str, Decimal], budgets: dict[str, Decimal]) -> dict[str, dict]:
    """Compute per-category remaining/overspend. Overspend is reported but NOT
    silently moved — reallocation requires explicit budget_adjustments (later)."""
    result = {}
    for cat, budget in budgets.items():
        used = spent.get(cat, Decimal("0"))
        result[cat] = {
            "budget": budget,
            "spent": used,
            "remaining": budget - used,
            "overspent": max(Decimal("0"), used - budget),
        }
    return result


def projected_savings(db: Session, user_id: int, d: date | None = None) -> Decimal:
    """income(confirmed) - bills due - spending so far - planned expenses.
    Returns Decimal; never negative-clamped (caller decides presentation)."""
    today = d or date.today()
    start, end = month_bounds(today)
    spent = spending_totals(db, user_id, start, today)
    total_spent = sum(spent.values(), Decimal("0"))

    bills_due = Decimal("0")
    for rp in db.scalars(
        select(RecurringPayment).where(
            RecurringPayment.user_id == user_id,
            RecurringPayment.status == "confirmed",
        )
    ).all():
        if rp.next_due_date and start <= rp.next_due_date <= end:
            bills_due += rp.amount

    income = Decimal("0")
    from app.database.models import IncomeSource
    for src in db.scalars(select(IncomeSource).where(IncomeSource.user_id == user_id)).all():
        if src.is_confirmed:
            income += src.amount  # monthly frequency assumed for Phase 1

    goal = db.scalar(select(SavingsGoal).where(SavingsGoal.user_id == user_id))
    goal_amt = goal.monthly_target if goal else Decimal("0")

    return income - total_spent - bills_due - goal_amt


def days_left_in_month(d: date | None = None) -> int:
    today = d or date.today()
    _, last_day = calendar.monthrange(today.year, today.month)
    return last_day - today.day + 1


def safe_daily_amount(projected: Decimal, days_left: int) -> Decimal:
    if days_left <= 0:
        return Decimal("0")
    return (projected / Decimal(days_left)).quantize(Decimal("1"))
