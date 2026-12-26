from datetime import date, datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, EmailStr, Field


# ---------- auth ----------
class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    display_name: str = Field(default="", max_length=200)


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: "UserOut"


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    display_name: str
    avatar_url: str | None
    profile_status: str
    created_at: datetime


# ---------- gmail accounts ----------
class GmailAccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email_address: str
    status: str
    verify_status: str
    verified_at: datetime | None
    is_primary: bool
    oauth_connected: bool = False
    last_synced_at: datetime | None
    last_error: str | None
    created_at: datetime


class GmailAccountCreate(BaseModel):
    email_address: EmailStr
    is_primary: bool = False


class VerifyOut(BaseModel):
    id: int
    verify_status: str
    verified_at: datetime | None
    detail: str


class SyncStateOut(BaseModel):
    gmail_account_id: int
    sync_status: str
    emails_examined: int
    transactions_found: int
    history_checkpoint: str | None
    last_error: str | None


# ---------- transactions ----------
class TransactionOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    merchant: str | None
    description: str | None
    amount: Decimal
    currency: str
    txn_date: date
    txn_time: str | None
    direction: str
    status: str
    category: str
    predicted_category: str | None
    classification_source: str | None
    correction_used: bool
    payment_method: str | None
    transaction_ref: str | None
    source: str
    payment_app_name: str | None = None
    financial_account_name: str | None = None
    recurring_payment_name: str | None = None
    is_bill: bool = False


class TransactionListOut(BaseModel):
    items: list[TransactionOut]
    total: int
    page: int
    page_size: int


class CategoryCorrectionIn(BaseModel):
    category: str = Field(min_length=1, max_length=50)


class TransactionCreate(BaseModel):
    merchant: str = Field(min_length=1, max_length=255)
    amount: Decimal = Field(gt=0)
    txn_date: date
    direction: str = "debit"
    category: str | None = None
    payment_app_id: int | None = None
    description: str | None = None


# ---------- accounts ----------
class FinancialAccountIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    account_type: str = "bank"
    institution: str | None = None
    masked_ref: str | None = None


class FinancialAccountOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    account_type: str
    institution: str | None
    masked_ref: str | None
    latest_balance: Decimal | None = None
    balance_as_of: date | None = None
    balance_is_confirmed: bool | None = None


class PaymentAppIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    financial_account_id: int | None = None
    is_bank_linked: bool = True


class PaymentAppOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    financial_account_id: int | None
    financial_account_name: str | None = None
    is_bank_linked: bool
    is_active: bool


class BalanceIn(BaseModel):
    balance: Decimal
    as_of: date
    is_confirmed: bool = False
    source: str | None = None


# ---------- income / budgets / savings / bills ----------
class IncomeSourceIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    amount: Decimal = Field(ge=0)
    frequency: str = "monthly"
    is_confirmed: bool = False
    expected_day: int | None = Field(default=None, ge=1, le=31)


class IncomeSourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    amount: Decimal
    frequency: str
    is_confirmed: bool
    expected_day: int | None


class IncomeSummaryOut(BaseModel):
    estimated_monthly_income: Decimal
    confirmed_monthly_income: Decimal
    sources: list[IncomeSourceOut]


class BudgetIn(BaseModel):
    category: str = Field(min_length=1, max_length=50)
    amount: Decimal = Field(ge=0)
    period: str = "monthly"


class BudgetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    category: str
    period: str
    amount: Decimal


class SavingsGoalIn(BaseModel):
    monthly_target: Decimal = Field(ge=0)


class SavingsGoalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    monthly_target: Decimal
    projected_savings: Decimal = Decimal("0")
    days_left_in_month: int = 0


class RecurringPaymentIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    amount: Decimal = Field(gt=0)
    frequency: str = "monthly"
    category: str = "Bills"
    due_day: int | None = Field(default=None, ge=1, le=31)
    next_due_date: date | None = None
    status: str | None = None
    is_planned_expense: bool = False


class RecurringPaymentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    amount: Decimal
    frequency: str
    category: str
    due_day: int | None
    next_due_date: date | None
    status: str
    is_planned_expense: bool
    detection_source: str | None


# ---------- profile / dashboard ----------
class CategorySpendOut(BaseModel):
    category: str
    spent: Decimal
    budget: Decimal | None = None
    remaining: Decimal | None = None


class ProfileSummaryOut(BaseModel):
    month: str
    total_income: Decimal
    total_expense: Decimal
    transaction_count: int
    spending_by_category: list[CategorySpendOut]
    savings_goal: Decimal
    projected_savings: Decimal
    accounts: list[FinancialAccountOut]
    upcoming_bills: list[RecurringPaymentOut]
    profile_status: str
