from datetime import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.connection import get_db
from app.database.models import (
    FinancialAccount,
    IncomeSource,
    MonthlyBudget,
    PlannedExpense,
    RecurringPayment,
    SavingsGoal,
    Transaction,
    User,
)
from app.services.ollama_service import advisor_reply

router = APIRouter(prefix="/api/chat", tags=["chat"])


class ChatIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


def _build_context(user: User, db: Session) -> str:
    now = datetime.now()
    month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    lines = [f"Today: {now.date().isoformat()}"]

    inc = db.scalars(select(IncomeSource).where(IncomeSource.user_id == user.id)).all()
    if inc:
        lines.append("Income: " + "; ".join(
            f"{i.name} ₹{float(i.amount):,.0f}/{i.frequency}{' (confirmed)' if i.is_confirmed else ''}" for i in inc))

    spend = db.scalar(select(func.sum(Transaction.amount)).where(
        Transaction.user_id == user.id, Transaction.direction == "debit",
        Transaction.txn_at >= month_start)) or 0
    earn = db.scalar(select(func.sum(Transaction.amount)).where(
        Transaction.user_id == user.id, Transaction.direction == "credit",
        Transaction.txn_at >= month_start)) or 0
    lines.append(f"This month so far: spent ₹{float(spend):,.0f}, received ₹{float(earn):,.0f}")

    cats = db.execute(
        select(Transaction.category, func.sum(Transaction.amount))
        .where(Transaction.user_id == user.id, Transaction.direction == "debit",
               Transaction.txn_at >= month_start)
        .group_by(Transaction.category).order_by(func.sum(Transaction.amount).desc()).limit(8)
    ).all()
    if cats:
        lines.append("Top spending categories: " + ", ".join(f"{c} ₹{float(a):,.0f}" for c, a in cats))

    recent = db.scalars(
        select(Transaction).where(Transaction.user_id == user.id)
        .order_by(Transaction.txn_at.desc()).limit(10)
    ).all()
    if recent:
        lines.append("Recent transactions:")
        for t in recent:
            lines.append(f"- {t.txn_at.date()} {t.direction} ₹{float(t.amount):,.0f} {t.category}"
                         + (f" ({t.merchant})" if t.merchant else ""))

    budgets = db.scalars(select(MonthlyBudget).where(MonthlyBudget.user_id == user.id)).all()
    if budgets:
        lines.append("Budgets: " + "; ".join(f"{b.category} ₹{float(b.amount):,.0f}/mo" for b in budgets))

    bills = db.scalars(select(RecurringPayment).where(
        RecurringPayment.user_id == user.id, RecurringPayment.is_active == True,  # noqa: E712
        RecurringPayment.is_confirmed == True)).all()  # noqa: E712
    if bills:
        lines.append("Confirmed bills: " + "; ".join(
            f"{b.merchant} ₹{float(b.amount):,.0f}/{b.frequency}" +
            (f" next {b.next_due.date().isoformat()}" if b.next_due else "") for b in bills))

    planned = db.scalars(select(PlannedExpense).where(PlannedExpense.user_id == user.id)).all()
    if planned:
        lines.append("Planned expenses: " + "; ".join(
            f"{p.name} ₹{float(p.amount):,.0f} on {p.planned_date.date().isoformat()}" for p in planned[:10]))

    goals = db.scalars(select(SavingsGoal).where(SavingsGoal.user_id == user.id)).all()
    if goals:
        lines.append("Savings goals: " + "; ".join(
            f"{g.name} ₹{float(g.current_saved):,.0f}/₹{float(g.target_amount):,.0f}" for g in goals))

    accs = db.scalars(select(FinancialAccount).where(
        FinancialAccount.user_id == user.id, FinancialAccount.is_active == True)).all()  # noqa: E712
    if accs:
        lines.append("Known account balances: " + "; ".join(
            f"{a.name} ₹{float(a.balance):,.0f}" for a in accs if a.balance is not None))

    return "\n".join(lines)


@router.post("")
async def chat(body: ChatIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    context = _build_context(user, db)
    reply = await advisor_reply(body.message, context)
    if reply is None:
        return {"reply": "The advisor is unavailable right now (local model not responding). Please try again in a moment.",
                "offline": True}
    return {"reply": reply, "offline": False}
