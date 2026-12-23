"""Savings goal."""
from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.connection import get_db
from app.database.models import SavingsGoal, User
from app.schemas import SavingsGoalIn, SavingsGoalOut
from app.services.budget_service import days_left_in_month, projected_savings

router = APIRouter(prefix="/savings", tags=["savings"])


@router.get("/goal", response_model=SavingsGoalOut)
def get_goal(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    goal = db.scalar(select(SavingsGoal).where(SavingsGoal.user_id == user.id))
    if goal is None:
        goal = SavingsGoal(user_id=user.id, monthly_target=0)
        db.add(goal)
        db.commit()
        db.refresh(goal)
    return SavingsGoalOut(
        monthly_target=goal.monthly_target,
        projected_savings=projected_savings(db, user.id),
        days_left_in_month=days_left_in_month(),
    )


@router.put("/goal", response_model=SavingsGoalOut)
def set_goal(payload: SavingsGoalIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    goal = db.scalar(select(SavingsGoal).where(SavingsGoal.user_id == user.id))
    if goal is None:
        goal = SavingsGoal(user_id=user.id)
        db.add(goal)
    goal.monthly_target = payload.monthly_target
    db.commit()
    db.refresh(goal)
    return SavingsGoalOut(
        monthly_target=goal.monthly_target,
        projected_savings=projected_savings(db, user.id),
        days_left_in_month=days_left_in_month(),
    )
