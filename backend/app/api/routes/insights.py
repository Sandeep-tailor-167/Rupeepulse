"""Deterministic AI-style insights computed from real user data (fast, no LLM)."""
import logging
from datetime import datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.connection import get_db
from app.database.models import (
    IncomeSource,
    MonthlyBudget,
    RecurringPayment,
    SavingsGoal,
    Transaction,
    User,
)

log = logging.getLogger("insights")
router = APIRouter(prefix="/api/insights", tags=["insights"])


def _month_bounds(now: datetime) -> tuple[datetime, datetime]:
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    end = (start.replace(year=now.year + 1, month=1) if now.month == 12
           else start.replace(month=now.month + 1))
    return start, end


@router.get("")
def insights(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    now = datetime.now()
    start, end = _month_bounds(now)
    month_ago = start - timedelta(days=1)
    prev_start = month_ago.replace(day=1)

    txns = db.scalars(select(Transaction).where(Transaction.user_id == user.id)).all()
    out: list[dict] = []

    def add(kind: str, title: str, text: str, tone: str = "info") -> None:
        out.append({"kind": kind, "title": title, "text": text, "tone": tone})

    spend_m = sum(float(t.amount) for t in txns if t.direction == "debit" and start <= t.txn_at < end)
    spend_p = sum(float(t.amount) for t in txns if t.direction == "debit" and prev_start <= t.txn_at < start)
    n_tx = len(txns)

    if n_tx == 0:
        add("empty", "No data yet", "Import a CSV or connect Gmail — insights appear once transactions exist.", "warn")
        return {"insights": out}

    add("total", "Transactions tracked", f"{n_tx} transactions on record.", "info")

    if spend_p > 0:
        delta = spend_m - spend_p
        pct = round(delta / spend_p * 100)
        add("trend", "Month-over-month spend",
            f"₹{spend_m:,.0f} so far this month vs ₹{spend_p:,.0f} last month ({pct:+d}%).",
            "warn" if delta > 0 else "good")

    cats: dict[str, float] = {}
    for t in txns:
        if t.direction == "debit" and start <= t.txn_at < end:
            cats[t.category] = cats.get(t.category, 0.0) + float(t.amount)
    if cats and spend_m > 0:
        top = max(cats.items(), key=lambda kv: kv[1])
        add("category", "Top category", f"{top[0]} leads at ₹{top[1]:,.0f} — {round(top[1]/spend_m*100)}% of this month's spend.", "info")
        if len(cats) > 1:
            second = sorted(cats.items(), key=lambda kv: kv[1], reverse=True)[1]
            add("category", "Runner-up", f"{second[0]} is second at ₹{second[1]:,.0f}.", "info")

    biggest = max((t for t in txns if t.direction == "debit"), key=lambda t: float(t.amount), default=None)
    if biggest:
        add("largest", "Largest payment", f"₹{float(biggest.amount):,.0f} to {biggest.merchant or biggest.counterparty or 'unknown'} on {biggest.txn_at.date()}.", "warn" if float(biggest.amount) > spend_m * 0.3 else "info")

    # budget overruns
    budgets = {b.category: float(b.amount) for b in db.scalars(
        select(MonthlyBudget).where(MonthlyBudget.user_id == user.id)).all()}
    for cat, spent in cats.items():
        if cat in budgets and budgets[cat] > 0:
            pct_used = spent / budgets[cat] * 100
            if pct_used >= 100:
                add("budget", f"{cat} budget exceeded", f"Spent ₹{spent:,.0f} vs ₹{budgets[cat]:,.0f} budget — over by ₹{spent-budgets[cat]:,.0f}.", "warn")
            elif pct_used >= 80:
                add("budget", f"{cat} budget nearly full", f"{round(pct_used)}% used — ₹{budgets[cat]-spent:,.0f} left this month.", "warn")

    # upcoming bills within 14 days
    soon = now + timedelta(days=14)
    bills = db.scalars(select(RecurringPayment).where(
        RecurringPayment.user_id == user.id, RecurringPayment.is_active == True,  # noqa: E712
        RecurringPayment.is_confirmed == True)).all()  # noqa: E712
    upcoming = []
    for b in bills:
        if b.next_due and b.next_due <= soon:
            days = (b.next_due.date() - now.date()).days
            upcoming.append((days, b))
    if upcoming:
        upcoming.sort(key=lambda x: x[0])
        d, b = upcoming[0]
        when = "today" if d == 0 else ("tomorrow" if d == 1 else f"in {d} days")
        add("bill", "Payment due soon", f"{b.merchant} ₹{float(b.amount):,.0f} is due {when}.", "warn")

    # savings goals
    goals = db.scalars(select(SavingsGoal).where(SavingsGoal.user_id == user.id)).all()
    active_goals = [g for g in goals if not g.is_completed]
    if active_goals:
        g = min(active_goals, key=lambda x: float(x.current_saved) / max(float(x.target_amount), 1))
        pct = round(float(g.current_saved) / float(g.target_amount) * 100)
        add("goal", "Savings goal", f"{g.name}: {pct}% saved (₹{float(g.current_saved):,.0f} of ₹{float(g.target_amount):,.0f}).", "good" if pct >= 50 else "info")

    # income
    inc = db.scalars(select(IncomeSource).where(
        IncomeSource.user_id == user.id, IncomeSource.is_confirmed == True)).all()  # noqa: E712
    if inc:
        monthly = sum(float(i.amount) * ({"weekly": 52/12, "monthly": 1.0, "yearly": 1/12}.get(i.frequency, 1.0))
                      for i in inc if i.frequency != "one-time")
        if monthly > 0 and spend_m > 0:
            add("savings", "Savings rate", f"You're spending ~{round(spend_m/monthly*100)}% of monthly income.", "good" if spend_m < monthly * 0.7 else "warn")

    if not out:
        add("info", "All quiet", "Keep tracking — insights get richer as data grows.", "info")
    return {"insights": out[:12]}
