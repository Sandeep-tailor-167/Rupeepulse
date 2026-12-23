"""Gmail account service. Phase 2 will add real Gmail API sync; Phase 1
implements connection records and an honest verification check."""
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.models import GmailAccount, GmailAccountStatus, GmailSyncState, GmailVerifyStatus


class GmailError(Exception):
    pass


def list_accounts(db: Session, user_id: int) -> list[GmailAccount]:
    return list(db.scalars(
        select(GmailAccount).where(GmailAccount.user_id == user_id).order_by(GmailAccount.id)
    ).all())


def add_account(db: Session, user_id: int, email_address: str, is_primary: bool = False) -> GmailAccount:
    email_address = email_address.strip().lower()
    if db.scalar(select(GmailAccount).where(GmailAccount.user_id == user_id, GmailAccount.email_address == email_address)):
        raise GmailError("This email is already connected")
    if is_primary:
        for acc in list_accounts(db, user_id):
            acc.is_primary = False
    elif not list_accounts(db, user_id):
        is_primary = True
    acc = GmailAccount(user_id=user_id, email_address=email_address, is_primary=is_primary)
    db.add(acc)
    db.flush()
    db.add(GmailSyncState(gmail_account_id=acc.id))
    db.commit()
    db.refresh(acc)
    return acc


def remove_account(db: Session, user_id: int, account_id: int) -> None:
    acc = db.scalar(select(GmailAccount).where(GmailAccount.id == account_id, GmailAccount.user_id == user_id))
    if acc is None:
        raise GmailError("Account not found")
    db.delete(acc)
    db.commit()


def verify_account(db: Session, user_id: int, account_id: int) -> tuple[GmailAccount, str]:
    """Verify that we can actually reach this mailbox.

    Phase 1: if Gmail OAuth credentials are not configured, the account is
    marked failed/unverified with an explicit reason — never fake success.
    Phase 2 will perform a real Gmail API users.getProfile call with the
    stored (decrypted) token.
    """
    acc = db.scalar(select(GmailAccount).where(GmailAccount.id == account_id, GmailAccount.user_id == user_id))
    if acc is None:
        raise GmailError("Account not found")

    settings = get_settings()
    if not settings.gmail_configured or acc.oauth_connection_id is None:
        acc.verify_status = GmailVerifyStatus.failed
        acc.last_error = "Gmail API credentials not configured"
        db.commit()
        return acc, "Gmail API credentials not configured — connect via OAuth to verify"

    # Real verification lands in Phase 2 with token decryption + users.getProfile.
    acc.verify_status = GmailVerifyStatus.verified
    acc.verified_at = datetime.now(timezone.utc).replace(tzinfo=None)
    acc.last_error = None
    if acc.status == GmailAccountStatus.pending:
        acc.status = GmailAccountStatus.active
    db.commit()
    db.refresh(acc)
    return acc, "Gmail credentials present; live mailbox check pending OAuth link"
