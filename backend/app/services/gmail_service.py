"""Gmail account service: OAuth connect flow, token lifecycle, verification,
sync-state helpers. Phase 2 adds real Gmail API integration."""
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import jwt
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.encryption import decrypt, encrypt
from app.core.security import decode_access_token
from app.database.models import (
    GmailAccount,
    GmailAccountStatus,
    GmailSyncState,
    GmailVerifyStatus,
    OAuthConnection,
    OAuthProvider,
    User,
)
from app.services import gmail_client

GMAIL_SCOPES = "openid email profile https://www.googleapis.com/auth/gmail.readonly"


class GmailError(Exception):
    pass


# ---------- listing / manual management ----------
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
    # Best-effort token revocation before delete.
    conn = db.get(OAuthConnection, acc.oauth_connection_id) if acc.oauth_connection_id else None
    if conn and conn.refresh_token_enc:
        try:
            gmail_client.revoke_token(decrypt(conn.refresh_token_enc))
        except Exception:
            pass
    db.delete(acc)
    db.commit()


# ---------- OAuth connect flow ----------
def _state_secret() -> str:
    return get_settings().app_secret_key


def build_oauth_url(user_id: int) -> str:
    """Google consent URL for Gmail readonly scope. State is a signed JWT
    binding the callback to this user (10-minute expiry)."""
    settings = get_settings()
    if not settings.gmail_configured:
        raise GmailError("Gmail OAuth is not configured on this server")
    state = jwt.encode(
        {"sub": str(user_id), "purpose": "gmail_connect", "jti": uuid.uuid4().hex,
         "iat": datetime.now(timezone.utc), "exp": datetime.now(timezone.utc) + timedelta(minutes=10)},
        _state_secret(), algorithm="HS256",
    )
    params = urlencode({
        "client_id": settings.gmail_client_id or settings.google_client_id,
        "redirect_uri": settings.gmail_redirect_uri,
        "response_type": "code",
        "scope": GMAIL_SCOPES,
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
    })
    return f"https://accounts.google.com/o/oauth2/v2/auth?{params}"


def _decode_state(state: str) -> int:
    try:
        payload = jwt.decode(state, _state_secret(), algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise GmailError("Invalid OAuth state") from exc
    if payload.get("purpose") != "gmail_connect":
        raise GmailError("Invalid OAuth state")
    return int(payload["sub"])


def handle_oauth_callback(db: Session, code: str, state: str) -> GmailAccount:
    """Exchange code, fetch mailbox identity, store encrypted tokens."""
    settings = get_settings()
    user_id = _decode_state(state)
    if not settings.gmail_configured:
        raise GmailError("Gmail OAuth is not configured on this server")

    tokens = gmail_client.exchange_code(
        code, settings.gmail_redirect_uri,
        settings.gmail_client_id or settings.google_client_id,
        settings.gmail_client_secret or settings.google_client_secret,
    )
    access_token = tokens["access_token"]
    profile = gmail_client.get_profile(access_token)
    email_address = (profile.get("emailAddress") or "").strip().lower()
    if not email_address:
        raise GmailError("Could not determine Gmail address")

    # Provider 'sub' — use the Google account email hash as stable id when
    # no id_token sub is available; refresh tokens are per-grant anyway.
    sub = f"gmail:{email_address}"

    conn = db.scalar(select(OAuthConnection).where(
        OAuthConnection.provider == OAuthProvider.google,
        OAuthConnection.provider_sub == sub,
    ))
    if conn is None:
        conn = OAuthConnection(user_id=user_id, provider=OAuthProvider.google, provider_sub=sub)
        db.add(conn)
        db.flush()

    conn.access_token_enc = encrypt(access_token)
    if tokens.get("refresh_token"):
        conn.refresh_token_enc = encrypt(tokens["refresh_token"])
    conn.token_expiry = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(
        seconds=int(tokens.get("expires_in", 3600)))
    conn.scopes = GMAIL_SCOPES

    acc = db.scalar(select(GmailAccount).where(
        GmailAccount.user_id == user_id, GmailAccount.email_address == email_address))
    if acc is None:
        acc = GmailAccount(user_id=user_id, email_address=email_address,
                           is_primary=not list_accounts(db, user_id))
        db.add(acc)
        db.flush()
        db.add(GmailSyncState(gmail_account_id=acc.id))
    acc.oauth_connection_id = conn.id
    acc.status = GmailAccountStatus.active
    acc.verify_status = GmailVerifyStatus.verified
    acc.verified_at = datetime.now(timezone.utc).replace(tzinfo=None)
    acc.last_error = None
    db.commit()
    db.refresh(acc)
    return acc


# ---------- token lifecycle ----------
def get_access_token(db: Session, account: GmailAccount) -> str:
    """Return a valid access token, refreshing when expired."""
    if account.oauth_connection_id is None:
        raise GmailError("Account has no OAuth connection — reconnect Gmail")
    conn = db.get(OAuthConnection, account.oauth_connection_id)
    if conn is None or not conn.refresh_token_enc:
        raise GmailError("No stored credentials — reconnect Gmail")

    now = datetime.now(timezone.utc).replace(tzinfo=None)
    if conn.access_token_enc and conn.token_expiry and conn.token_expiry > now + timedelta(seconds=60):
        return decrypt(conn.access_token_enc)

    settings = get_settings()
    try:
        tokens = gmail_client.refresh_access_token(
            decrypt(conn.refresh_token_enc),
            settings.gmail_client_id or settings.google_client_id,
            settings.gmail_client_secret or settings.google_client_secret,
        )
    except gmail_client.GmailAPIError as exc:
        account.status = GmailAccountStatus.needs_attention
        account.last_error = f"token refresh failed: {exc}"
        db.commit()
        raise GmailError("Gmail token refresh failed — reconnect the account") from exc

    conn.access_token_enc = encrypt(tokens["access_token"])
    conn.token_expiry = now + timedelta(seconds=int(tokens.get("expires_in", 3600)))
    if tokens.get("refresh_token"):
        conn.refresh_token_enc = encrypt(tokens["refresh_token"])
    db.commit()
    return tokens["access_token"]


# ---------- verification & sync state ----------
def verify_account(db: Session, user_id: int, account_id: int) -> tuple[GmailAccount, str]:
    """Real verification: call Gmail users.getProfile with the stored token."""
    acc = db.scalar(select(GmailAccount).where(GmailAccount.id == account_id, GmailAccount.user_id == user_id))
    if acc is None:
        raise GmailError("Account not found")
    try:
        token = get_access_token(db, acc)
        profile = gmail_client.get_profile(token)
    except (GmailError, gmail_client.GmailAPIError) as exc:
        acc.verify_status = GmailVerifyStatus.failed
        acc.last_error = str(exc)[:500]
        db.commit()
        return acc, f"Verification failed: {exc}"

    acc.verify_status = GmailVerifyStatus.verified
    acc.verified_at = datetime.now(timezone.utc).replace(tzinfo=None)
    acc.status = GmailAccountStatus.active
    acc.history_id = acc.history_id or str(profile.get("historyId", ""))
    acc.last_error = None
    db.commit()
    db.refresh(acc)
    return acc, f"Verified {profile.get('emailAddress', acc.email_address)} — {profile.get('messagesTotal', '?')} messages"


def get_sync_state(db: Session, account_id: int) -> GmailSyncState | None:
    return db.scalar(select(GmailSyncState).where(GmailSyncState.gmail_account_id == account_id))


def register_watch(db: Session, account: GmailAccount) -> dict | None:
    """Register Gmail push notifications if a Pub/Sub topic is configured."""
    settings = get_settings()
    if not settings.gmail_pubsub_topic:
        return None
    token = get_access_token(db, account)
    result = gmail_client.watch(token, settings.gmail_pubsub_topic)
    if result.get("expiration"):
        account.watch_expiration = datetime.fromtimestamp(
            int(result["expiration"]) / 1000, tz=timezone.utc).replace(tzinfo=None)
        db.commit()
    return result
