"""Category budgets + rollover view."""
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.connection import get_db
from app.database.models import Budget, User
from app.schemas import BudgetIn, BudgetOut
from app.services.budget_service import category_spending, rollover_allocations
from app.services.transaction_service import month_bounds

router = APIRouter(prefix="/budgets", tags=["budgets"])


@router.get("", response_model=list[BudgetOut])
def list_budgets(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.scalars(select(Budget).where(Budget.user_id == user.id, Budget.period == "monthly")).all()


@router.put("/{category}", response_model=BudgetOut)
def upsert_budget(
    category: str,
    payload: BudgetIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    budget = db.scalar(select(Budget).where(
        Budget.user_id == user.id, Budget.category == category, Budget.period == payload.period))
    if budget is None:
        budget = Budget(user_id=user.id, category=category, period=payload.period, amount=payload.amount)
        db.add(budget)
    else:
        budget.amount = payload.amount
    db.commit()
    db.refresh(budget)
    return budget


@router.delete("/{category}", status_code=204)
def delete_budget(category: str, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    budget = db.scalar(select(Budget).where(Budget.user_id == user.id, Budget.category == category))
    if budget is not None:
        db.delete(budget)
        db.commit()
    return None


@router.get("/rollover")
def rollover(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    """Category spend vs budget with overspend flags. Overspend is reported,
    never silently reallocated."""
    start, end = month_bounds()
    spent = category_spending(db, user.id)
    budgets = {b.category: b.amount for b in db.scalars(
        select(Budget).where(Budget.user_id == user.id, Budget.period == "monthly")).all()}
    alloc = rollover_allocations(spent, budgets)
    return {"month_start": start.isoformat(), "month_end": end.isoformat(), "categories": alloc}
