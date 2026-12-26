"""Identity models: users, OAuth connections, Gmail accounts, sync state."""
import enum
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.connection import Base


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True, nullable=False, index=True)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    avatar_url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    profile_status: Mapped[str] = mapped_column(String(20), default="INITIAL", nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    oauth_connections: Mapped[list["OAuthConnection"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )
    gmail_accounts: Mapped[list["GmailAccount"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class OAuthProvider(str, enum.Enum):
    google = "google"


class OAuthConnection(Base):
    __tablename__ = "oauth_connections"
    __table_args__ = (UniqueConstraint("provider", "provider_sub", name="uq_oauth_provider_sub"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    provider: Mapped[OAuthProvider] = mapped_column(Enum(OAuthProvider), nullable=False)
    provider_sub: Mapped[str] = mapped_column(String(255), nullable=False)
    access_token_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    refresh_token_enc: Mapped[str | None] = mapped_column(Text, nullable=True)
    token_expiry: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    scopes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    user: Mapped[User] = relationship(back_populates="oauth_connections")


class GmailAccountStatus(str, enum.Enum):
    pending = "pending"
    active = "active"
    needs_attention = "needs_attention"
    revoked = "revoked"
    failed = "failed"


class GmailVerifyStatus(str, enum.Enum):
    unverified = "unverified"
    verified = "verified"
    failed = "failed"


class GmailAccount(Base):
    __tablename__ = "gmail_accounts"
    __table_args__ = (UniqueConstraint("user_id", "email_address", name="uq_gmail_user_email"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    email_address: Mapped[str] = mapped_column(String(320), nullable=False)
    oauth_connection_id: Mapped[int | None] = mapped_column(
        ForeignKey("oauth_connections.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[GmailAccountStatus] = mapped_column(
        Enum(GmailAccountStatus), default=GmailAccountStatus.pending, nullable=False
    )
    verify_status: Mapped[GmailVerifyStatus] = mapped_column(
        Enum(GmailVerifyStatus), default=GmailVerifyStatus.unverified, nullable=False
    )
    verified_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    history_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    watch_expiration: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    @property
    def oauth_connected(self) -> bool:
        return self.oauth_connection_id is not None

    user: Mapped[User] = relationship(back_populates="gmail_accounts")
    sync_state: Mapped["GmailSyncState | None"] = relationship(
        back_populates="gmail_account", uselist=False, cascade="all, delete-orphan"
    )


class GmailSyncState(Base):
    __tablename__ = "gmail_sync_state"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    gmail_account_id: Mapped[int] = mapped_column(
        ForeignKey("gmail_accounts.id", ondelete="CASCADE"), unique=True, nullable=False
    )
    history_checkpoint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    sync_status: Mapped[str] = mapped_column(String(20), default="INITIAL", nullable=False)
    emails_examined: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    transactions_found: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime, server_default=func.now(), onupdate=func.now()
    )

    gmail_account: Mapped[GmailAccount] = relationship(back_populates="sync_state")


class ProcessedEmail(Base):
    """Tracks which Gmail message ids have already been through the pipeline
    so re-syncs don't re-fetch bodies or re-run extraction."""
    __tablename__ = "processed_emails"
    __table_args__ = (UniqueConstraint("gmail_account_id", "message_id", name="uq_processed_gmail_msg"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    gmail_account_id: Mapped[int] = mapped_column(
        ForeignKey("gmail_accounts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    message_id: Mapped[str] = mapped_column(String(64), nullable=False)
    outcome: Mapped[str] = mapped_column(String(20), nullable=False)  # transaction|bill|noise|duplicate|failed
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class SyncJobStatus(str, enum.Enum):
    queued = "queued"
    running = "running"
    completed = "completed"
    failed = "failed"
    cancelled = "cancelled"


class SyncJob(Base):
    __tablename__ = "sync_jobs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    gmail_account_id: Mapped[int] = mapped_column(
        ForeignKey("gmail_accounts.id", ondelete="CASCADE"), nullable=False, index=True
    )
    job_type: Mapped[str] = mapped_column(String(20), nullable=False)  # historical | incremental
    status: Mapped[SyncJobStatus] = mapped_column(
        Enum(SyncJobStatus), default=SyncJobStatus.queued, nullable=False
    )
    progress_examined: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    progress_total: Mapped[int | None] = mapped_column(Integer, nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
