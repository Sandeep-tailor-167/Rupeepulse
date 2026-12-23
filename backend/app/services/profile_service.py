"""Profile aggregation for the dashboard."""
from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import (
    AccountBalance,
    FinancialAccount,
    IncomeSource,
    SavingsGoal,
    Transaction,
    TransactionDirection,
)
from app.services.budget_service import category_spending, days_left_in_month, projected_savings
from app.services.recurring_service import upcoming_bills
from app.services.transaction_service import month_bounds


def month_key(d: date) -> str:
    return f"{d.year:04d}-{d.month:02d}"


def profile_summary(db: Session, user_id: int, d: date | None = None) -> dict:
    today = d or date.today()
    start, end = month_bounds(today)

    def _total(direction: str) -> Decimal:
        val = db.scalar(
            select(func.coalesce(func.sum(Transaction.amount), 0)).where(
                Transaction.user_id == user_id,
                Transaction.txn_date >= start,
                Transaction.txn_date <= end,
                Transaction.direction == TransactionDirection(direction),
            )
        )
        return Decimal(str(val or 0))

    income_rows = _total("credit")
    expense_rows = _total("debit")

    count = db.scalar(
        select(func.count(Transaction.id)).where(
            Transaction.user_id == user_id,
            Transaction.txn_date >= start,
            Transaction.txn_date <= end,
        )
    ) or 0

    spent_by_cat = category_spending(db, user_id, today)

    goal = db.scalar(select(SavingsGoal).where(SavingsGoal.user_id == user_id))
    goal_amt = goal.monthly_target if goal else Decimal("0")
    proj = projected_savings(db, user_id, today)

    accounts = []
    for fa in db.scalars(select(FinancialAccount).where(FinancialAccount.user_id == user_id)).all():
        bal = db.scalars(
            select(AccountBalance)
            .where(AccountBalance.financial_account_id == fa.id)
            .order_by(AccountBalance.as_of.desc(), AccountBalance.id.desc())
            .limit(1)
        ).first()
        accounts.append({
            "id": fa.id,
            "name": fa.name,
            "account_type": fa.account_type.value if hasattr(fa.account_type, "value") else fa.account_type,
            "institution": fa.institution,
            "masked_ref": fa.masked_ref,
            "latest_balance": bal.balance if bal else None,
            "balance_as_of": bal.as_of if bal else None,
            "balance_is_confirmed": bal.is_confirmed if bal else None,
        })

    return {
        "month": month_key(today),
        "total_income": Decimal(str(income_rows)),
        "total_expense": Decimal(str(expense_rows)),
        "transaction_count": count,
        "spending_by_category": [
            {"category": cat, "spent": amt} for cat, amt in sorted(spent_by_cat.items())
        ],
        "savings_goal": goal_amt,
        "projected_savings": proj,
        "days_left_in_month": days_left_in_month(today),
        "accounts": accounts,
        "upcoming_bills": [
            {
                "id": rp.id, "name": rp.name, "amount": rp.amount,
                "frequency": rp.frequency.value if hasattr(rp.frequency, "value") else rp.frequency,
                "category": rp.category, "due_day": rp.due_day,
                "next_due_date": rp.next_due_date,
                "status": rp.status.value if hasattr(rp.status, "value") else rp.status,
                "is_planned_expense": rp.is_planned_expense,
                "detection_source": rp.detection_source,
            }
            for rp in upcoming_bills(db, user_id)
        ],
    }


def income_summary(db: Session, user_id: int) -> dict:
    sources = db.scalars(
        select(IncomeSource).where(IncomeSource.user_id == user_id).order_by(IncomeSource.name)
    ).all()
    estimated = Decimal("0")
    confirmed = Decimal("0")
    for s in sources:
        if s.is_confirmed:
            confirmed += s.amount
        else:
            estimated += s.amount
    return {
        "estimated_monthly_income": estimated,
        "confirmed_monthly_income": confirmed,
        "sources": sources,
    }
