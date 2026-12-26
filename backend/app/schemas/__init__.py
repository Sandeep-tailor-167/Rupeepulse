from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


class FirebaseAuthIn(BaseModel):
    id_token: str


class UserOut(BaseModel):
    id: int
    email: str
    display_name: str | None
    photo_url: str | None
    is_beta_tester: bool

    model_config = {"from_attributes": True}


class AuthOut(BaseModel):
    token: str
    user: UserOut


class GmailAccountOut(BaseModel):
    id: int
    gmail_address: str
    status: str
    sync_status: str
    last_scan_at: datetime | None
    last_sync_at: datetime | None
    error: str | None

    model_config = {"from_attributes": True}


class TransactionIn(BaseModel):
    direction: Literal["debit", "credit"]
    amount: float = Field(gt=0)
    merchant: str | None = None
    counterparty: str | None = None
    category: str | None = None
    txn_at: datetime
    tx_ref: str | None = None
    payment_app: str | None = None
    note: str | None = None


class TransactionUpdate(BaseModel):
    category: str | None = None
    merchant: str | None = None
    note: str | None = None
    is_bill: bool | None = None


class TransactionOut(BaseModel):
    id: int
    source: str
    direction: str
    amount: float
    currency: str
    merchant: str | None
    counterparty: str | None
    category: str
    payment_app: str | None
    tx_ref: str | None
    status: str
    txn_at: datetime
    is_bill: bool
    verified: bool
    gmail_message_id: str | None

    model_config = {"from_attributes": True}


class ProfileSummary(BaseModel):
    month_spend: float
    month_income: float
    total_transactions: int
    today_transactions: int
    emails_examined: int
    emails_with_payment: int
    emails_no_payment: int
    gmail_connected: bool
    sync_running: bool
    sync_percent: float | None
    categories: dict[str, float]
