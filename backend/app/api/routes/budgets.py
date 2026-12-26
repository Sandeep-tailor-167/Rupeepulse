from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.connection import get_db
from app.database.models import MonthlyBudget, SavingsGoal, Transaction, User
from app.schemas.budgets import BudgetIn, BudgetPatch, GoalIn, GoalPatch

router = APIRouter(prefix="/api", tags=["budgets"])


def _month_start() -> datetime:
    now = datetime.now()
    return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


# ---------------- Monthly budgets ----------------

@router.get("/budgets")
def list_budgets(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [
        {"id": b.id, "category": b.category, "amount": float(b.amount)}
        for b in db.scalars(select(MonthlyBudget).where(MonthlyBudget.user_id == user.id)).all()
    ]


@router.get("/budgets/summary")
def budget_summary(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Per-category: budget vs actual debit spend this month, remaining, daily pace."""
    start = _month_start()
    now = datetime.now()
    days_in_month = (datetime(now.year + (now.month == 12), now.month % 12 + 1, 1)
                     - datetime(now.year, now.month, 1)).days
    days_left = max(1, days_in_month - now.day + 1)

    spent_rows = db.execute(
        select(Transaction.category, func.sum(Transaction.amount))
        .where(Transaction.user_id == user.id,
               Transaction.direction == "debit",
               Transaction.status == "success",
               Transaction.txn_at >= start)
        .group_by(Transaction.category)
    ).all()
    spent = {cat: float(amt or 0) for cat, amt in spent_rows}

    budgets = db.scalars(select(MonthlyBudget).where(MonthlyBudget.user_id == user.id)).all()
    out = []
    for b in budgets:
        used = spent.get(b.category, 0.0)
        remaining = float(b.amount) - used
        out.append({
            "category": b.category,
            "budget": float(b.amount),
            "spent": round(used, 2),
            "remaining": round(remaining, 2),
            "pct_used": round(used / float(b.amount) * 100, 1) if float(b.amount) > 0 else (100.0 if used > 0 else 0.0),
            "daily_allowance": round(max(0, remaining) / days_left, 2),
            "over_budget": remaining < 0,
        })
    return {"month_start": start.isoformat(), "days_left": days_left, "categories": out}


@router.post("/budgets", status_code=201)
def set_budget(body: BudgetIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    existing = db.scalar(select(MonthlyBudget).where(
        MonthlyBudget.user_id == user.id, MonthlyBudget.category == body.category))
    if existing:
        existing.amount = body.amount
        db.commit()
        return {"id": existing.id, "updated": True}
    b = MonthlyBudget(user_id=user.id, category=body.category, amount=body.amount)
    db.add(b)
    db.commit()
    db.refresh(b)
    return {"id": b.id, "updated": False}


@router.patch("/budgets/{budget_id}")
def patch_budget(budget_id: int, body: BudgetPatch,
                 user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    b = db.scalar(select(MonthlyBudget).where(MonthlyBudget.id == budget_id, MonthlyBudget.user_id == user.id))
    if not b:
        raise HTTPException(404, "Budget not found")
    if body.amount is not None:
        b.amount = body.amount
    db.commit()
    return {"ok": True}


@router.delete("/budgets/{budget_id}", status_code=204)
def delete_budget(budget_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    b = db.scalar(select(MonthlyBudget).where(MonthlyBudget.id == budget_id, MonthlyBudget.user_id == user.id))
    if not b:
        raise HTTPException(404, "Budget not found")
    db.delete(b)
    db.commit()


# ---------------- Savings goals ----------------

@router.get("/goals")
def list_goals(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [
        {"id": g.id, "name": g.name, "target_amount": float(g.target_amount),
         "target_date": g.target_date.isoformat() if g.target_date else None,
         "monthly_contribution": float(g.monthly_contribution) if g.monthly_contribution is not None else None,
         "current_saved": float(g.current_saved), "is_completed": g.is_completed}
        for g in db.scalars(select(SavingsGoal).where(SavingsGoal.user_id == user.id)).all()
    ]


@router.get("/goals/summary")
def goals_summary(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Progress + on-track projection for each goal."""
    now = datetime.now()
    out = []
    for g in db.scalars(select(SavingsGoal).where(SavingsGoal.user_id == user.id)).all():
        remaining = max(0.0, float(g.target_amount) - float(g.current_saved))
        months_left = None
        if g.target_date:
            td = g.target_date if g.target_date.tzinfo is None else g.target_date.replace(tzinfo=None)
            months_left = max(0.0, (td.year - now.year) * 12 + (td.month - now.month) + (td.day - now.day) / 30)
        needed_per_month = round(remaining / months_left, 2) if months_left and months_left > 0 else None
        out.append({
            "id": g.id, "name": g.name,
            "target": float(g.target_amount), "saved": float(g.current_saved),
            "remaining": round(remaining, 2),
            "pct": round(float(g.current_saved) / float(g.target_amount) * 100, 1) if float(g.target_amount) else 0,
            "target_date": g.target_date.isoformat() if g.target_date else None,
            "months_left": round(months_left, 1) if months_left is not None else None,
            "needed_per_month": needed_per_month,
            "monthly_contribution": float(g.monthly_contribution) if g.monthly_contribution is not None else None,
            "is_completed": g.is_completed,
            "on_track": (g.monthly_contribution is not None and needed_per_month is not None
                         and float(g.monthly_contribution) >= needed_per_month) if needed_per_month else None,
        })
    return out


@router.post("/goals", status_code=201)
def add_goal(body: GoalIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    g = SavingsGoal(user_id=user.id, name=body.name, target_amount=body.target_amount,
                    target_date=body.target_date, monthly_contribution=body.monthly_contribution,
                    current_saved=body.current_saved,
                    is_completed=body.current_saved >= body.target_amount)
    db.add(g)
    db.commit()
    db.refresh(g)
    return {"id": g.id}


@router.patch("/goals/{goal_id}")
def patch_goal(goal_id: int, body: GoalPatch,
               user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    g = db.scalar(select(SavingsGoal).where(SavingsGoal.id == goal_id, SavingsGoal.user_id == user.id))
    if not g:
        raise HTTPException(404, "Goal not found")
    data = body.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(g, k, v)
    if "current_saved" in data or "target_amount" in data:
        g.is_completed = float(g.current_saved) >= float(g.target_amount)
    db.commit()
    return {"ok": True}


@router.delete("/goals/{goal_id}", status_code=204)
def delete_goal(goal_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    g = db.scalar(select(SavingsGoal).where(SavingsGoal.id == goal_id, SavingsGoal.user_id == user.id))
    if not g:
        raise HTTPException(404, "Goal not found")
    db.delete(g)
    db.commit()


