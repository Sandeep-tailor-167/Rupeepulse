from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class AccountIn(BaseModel):
    name: str
    kind: Literal["bank", "wallet"] = "bank"
    balance: float | None = None


class PaymentAppIn(BaseModel):
    name: str
    linked_account_id: int | None = None
    balance: float | None = None
    is_standalone: bool = False


class AccountPatch(BaseModel):
    name: str | None = None
    balance: float | None = None
    is_active: bool | None = None
    linked_account_id: int | None = None


class IncomeIn(BaseModel):
    name: str = "Salary"
    amount: float = Field(gt=0)
    frequency: Literal["monthly", "weekly", "yearly", "one-time"] = "monthly"
    is_confirmed: bool = False


class BillIn(BaseModel):
    merchant: str
    amount: float = Field(gt=0)
    frequency: Literal["weekly", "monthly", "yearly"] = "monthly"
    category: str = "Bills"
    next_due: datetime | None = None
    is_confirmed: bool = True


class BillPatch(BaseModel):
    merchant: str | None = None
    amount: float | None = None
    frequency: str | None = None
    category: str | None = None
    next_due: datetime | None = None
    is_confirmed: bool | None = None
    is_active: bool | None = None


class PlannedExpenseIn(BaseModel):
    name: str
    amount: float = Field(gt=0)
    category: str = "Other"
    planned_date: datetime
    frequency: Literal["once", "weekly", "monthly"] = "once"


class PlannedPatch(BaseModel):
    name: str | None = None
    amount: float | None = None
    category: str | None = None
    planned_date: datetime | None = None
    frequency: str | None = None
