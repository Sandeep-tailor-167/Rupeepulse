from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.connection import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    firebase_uid: Mapped[str] = mapped_column(String(128), unique=True, index=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    display_name: Mapped[str | None] = mapped_column(String(255))
    photo_url: Mapped[str | None] = mapped_column(String(512))
    is_beta_tester: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    gmail_accounts: Mapped[list["GmailAccount"]] = relationship(back_populates="user")
    transactions: Mapped[list["Transaction"]] = relationship(back_populates="user")
    sync_jobs: Mapped[list["SyncJob"]] = relationship(back_populates="user")


class GmailAccount(Base):
    __tablename__ = "gmail_accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    gmail_address: Mapped[str] = mapped_column(String(255))
    encrypted_refresh_token: Mapped[str] = mapped_column(Text)
    scopes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(32), default="active")  # active|revoked|error
    history_id: Mapped[str | None] = mapped_column(String(64))
    last_scan_at: Mapped[datetime | None] = mapped_column(DateTime)
    last_sync_at: Mapped[datetime | None] = mapped_column(DateTime)
    sync_status: Mapped[str] = mapped_column(String(32), default="idle")  # idle|running|completed|failed
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    user: Mapped[User] = relationship(back_populates="gmail_accounts")

    __table_args__ = (
        UniqueConstraint("user_id", "gmail_address", name="uq_user_gmail"),
    )


class SyncJob(Base):
    __tablename__ = "sync_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    gmail_account_id: Mapped[int | None] = mapped_column(
        ForeignKey("gmail_accounts.id", ondelete="SET NULL")
    )
    kind: Mapped[str] = mapped_column(String(32), default="history")  # history|incremental
    status: Mapped[str] = mapped_column(String(32), default="running")  # running|completed|failed
    emails_examined: Mapped[int] = mapped_column(Integer, default=0)
    transactions_found: Mapped[int] = mapped_column(Integer, default=0)
    total_estimate: Mapped[int | None] = mapped_column(Integer)
    started_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(DateTime)
    error: Mapped[str | None] = mapped_column(Text)

    user: Mapped[User] = relationship(back_populates="sync_jobs")


class Transaction(Base):
    __tablename__ = "transactions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    gmail_account_id: Mapped[int | None] = mapped_column(
        ForeignKey("gmail_accounts.id", ondelete="SET NULL")
    )
    source: Mapped[str] = mapped_column(String(16), default="gmail")  # gmail|csv|manual
    direction: Mapped[str] = mapped_column(String(8))  # debit|credit
    amount: Mapped[float] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(8), default="INR")
    merchant: Mapped[str | None] = mapped_column(String(255))
    counterparty: Mapped[str | None] = mapped_column(String(255))
    category: Mapped[str] = mapped_column(String(64), default="Other", index=True)
    predicted_category: Mapped[str | None] = mapped_column(String(64))
    payment_method: Mapped[str | None] = mapped_column(String(64))
    payment_app: Mapped[str | None] = mapped_column(String(64))
    tx_ref: Mapped[str | None] = mapped_column(String(128))  # UTR / transaction id
    status: Mapped[str] = mapped_column(String(32), default="success")
    balance_after: Mapped[float | None] = mapped_column(Numeric(12, 2))
    txn_at: Mapped[datetime] = mapped_column(DateTime, index=True)
    is_bill: Mapped[bool] = mapped_column(Boolean, default=False)
    verified: Mapped[bool] = mapped_column(Boolean, default=False)  # extracted & validated
    note: Mapped[str | None] = mapped_column(String(255))  # e.g. "no_payment_detected"
    gmail_message_id: Mapped[str | None] = mapped_column(String(64), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    user: Mapped[User] = relationship(back_populates="transactions")

    __table_args__ = (
        Index("ix_tx_user_date", "user_id", "txn_at"),
        Index("ix_tx_user_cat_date", "user_id", "category", "txn_at"),
    )


class ScannedEmail(Base):
    """Lightweight record of examined emails + outcome (no body stored)."""

    __tablename__ = "scanned_emails"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    gmail_account_id: Mapped[int] = mapped_column(
        ForeignKey("gmail_accounts.id", ondelete="CASCADE"), index=True
    )
    gmail_message_id: Mapped[str] = mapped_column(String(64))
    subject: Mapped[str | None] = mapped_column(String(512))
    sender: Mapped[str | None] = mapped_column(String(255))
    result: Mapped[str] = mapped_column(String(32))  # transaction|no_payment|skipped|error
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    __table_args__ = (
        UniqueConstraint("gmail_account_id", "gmail_message_id", name="uq_scan_msg"),
    )


class FinancialAccount(Base):
    """Underlying bank account or standalone wallet (avoids double counting)."""

    __tablename__ = "financial_accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(128))
    kind: Mapped[str] = mapped_column(String(32), default="bank")  # bank|wallet
    balance: Mapped[float | None] = mapped_column(Numeric(12, 2))
    currency: Mapped[str] = mapped_column(String(8), default="INR")
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class PaymentApp(Base):
    """UPI app / wallet that may link to a financial account."""

    __tablename__ = "payment_apps"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(64))  # GPay, PhonePe, Paytm, FamApp...
    linked_account_id: Mapped[int | None] = mapped_column(
        ForeignKey("financial_accounts.id", ondelete="SET NULL")
    )
    balance: Mapped[float | None] = mapped_column(Numeric(12, 2))
    is_standalone: Mapped[bool] = mapped_column(Boolean, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class IncomeSource(Base):
    __tablename__ = "income_sources"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(128), default="Salary")
    amount: Mapped[float] = mapped_column(Numeric(12, 2))
    frequency: Mapped[str] = mapped_column(String(32), default="monthly")
    is_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class RecurringPayment(Base):
    """Detected or user-added bill/subscription candidate."""

    __tablename__ = "recurring_payments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    merchant: Mapped[str] = mapped_column(String(255))
    amount: Mapped[float] = mapped_column(Numeric(12, 2))
    frequency: Mapped[str] = mapped_column(String(32), default="monthly")
    category: Mapped[str] = mapped_column(String(64), default="Bills")
    next_due: Mapped[datetime | None] = mapped_column(DateTime)
    is_confirmed: Mapped[bool] = mapped_column(Boolean, default=False)  # candidate until confirmed
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    occurrences: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class PlannedExpense(Base):
    __tablename__ = "planned_expenses"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(255))
    amount: Mapped[float] = mapped_column(Numeric(12, 2))
    category: Mapped[str] = mapped_column(String(64), default="Other")
    planned_date: Mapped[datetime] = mapped_column(DateTime)
    frequency: Mapped[str] = mapped_column(String(32), default="once")  # once|weekly|monthly
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class MonthlyBudget(Base):
    """Per-category monthly spending budget (applies every month)."""

    __tablename__ = "monthly_budgets"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    category: Mapped[str] = mapped_column(String(64))
    amount: Mapped[float] = mapped_column(Numeric(12, 2))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    __table_args__ = (
        UniqueConstraint("user_id", "category", name="uq_user_budget_cat"),
    )


class SavingsGoal(Base):
    """A savings target with optional monthly contribution."""

    __tablename__ = "savings_goals"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(128))
    target_amount: Mapped[float] = mapped_column(Numeric(12, 2))
    target_date: Mapped[datetime | None] = mapped_column(DateTime)
    monthly_contribution: Mapped[float | None] = mapped_column(Numeric(12, 2))
    current_saved: Mapped[float] = mapped_column(Numeric(12, 2), default=0)
    is_completed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Category(Base):
    __tablename__ = "categories"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), unique=True)
    kind: Mapped[str] = mapped_column(String(16), default="expense")  # expense|income|transfer
    icon: Mapped[str | None] = mapped_column(String(64))
