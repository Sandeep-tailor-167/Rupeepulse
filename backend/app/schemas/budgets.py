from datetime import datetime

from pydantic import BaseModel, Field


class BudgetIn(BaseModel):
    category: str
    amount: float = Field(ge=0)


class BudgetPatch(BaseModel):
    amount: float | None = Field(default=None, ge=0)


class GoalIn(BaseModel):
    name: str
    target_amount: float = Field(gt=0)
    target_date: datetime | None = None
    monthly_contribution: float | None = Field(default=None, ge=0)
    current_saved: float = Field(default=0, ge=0)


class GoalPatch(BaseModel):
    name: str | None = None
    target_amount: float | None = Field(default=None, gt=0)
    target_date: datetime | None = None
    monthly_contribution: float | None = Field(default=None, ge=0)
    current_saved: float | None = Field(default=None, ge=0)
    is_completed: bool | None = None
