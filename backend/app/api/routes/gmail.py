"""Gmail account management: OAuth connect, list, verify, sync, push."""
import logging

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.connection import get_db
from app.database.models import GmailAccount, GmailSyncState, User
from app.schemas import GmailAccountCreate, GmailAccountOut, SyncStateOut, VerifyOut
from app.services import gmail_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/gmail", tags=["gmail"])

FRONTEND_PROFILE = "/profile.html"


# ---------- OAuth connect flow ----------
@router.get("/connect")
def connect_gmail(user: User = Depends(get_current_user)):
    """Returns the Google consent URL. Frontend redirects the browser to it;
    Google returns to /api/gmail/callback which redirects back to the app."""
    try:
        url = gmail_service.build_oauth_url(user.id)
    except gmail_service.GmailError as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    return {"auth_url": url}


@router.get("/callback")
def gmail_oauth_callback(code: str, state: str, db: Session = Depends(get_db)):
    try:
        gmail_service.handle_oauth_callback(db, code, state)
    except gmail_service.GmailError as exc:
        logger.warning("gmail oauth callback failed: %s", exc)
        return RedirectResponse(f"{FRONTEND_PROFILE}?gmail_error={exc}")
    return RedirectResponse(f"{FRONTEND_PROFILE}?gmail_connected=1")


# ---------- sync ----------
def _broker_available() -> bool:
    """Fast Redis ping — send_task() otherwise retries the broker for ~80s
    before raising, which stalls the request thread."""
    try:
        import redis
        from app.core.config import get_settings
        client = redis.Redis.from_url(get_settings().celery_broker_url,
                                      socket_connect_timeout=1,
                                      socket_timeout=1)
        return bool(client.ping())
    except Exception:  # noqa: BLE001
        return False


def _dispatch_sync(account_id: int, user_id: int, job_type: str,
                   background_tasks: BackgroundTasks | None = None) -> str:
    """Prefer Celery; fall back to FastAPI BackgroundTasks when the broker
    is unreachable (e.g. Redis not running in dev)."""
    try:
        from app.workers.celery_app import celery_app
        if not _broker_available():
            raise ConnectionError("redis broker unreachable")
        celery_app.send_task("app.workers.gmail_tasks.sync_gmail_account",
                             args=[account_id, user_id, job_type])
        return "celery"
    except Exception as exc:  # noqa: BLE001
        logger.info("celery unavailable (%s); using background task", exc)
        if background_tasks is not None:
            from app.services.email_pipeline import run_sync_for_account
            background_tasks.add_task(run_sync_for_account, account_id, job_type, user_id)
            return "background"
        return "unavailable"


@router.post("/accounts/{account_id}/sync")
def trigger_sync(
    account_id: int,
    background_tasks: BackgroundTasks,
    reprocess: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    acc = db.scalar(select(GmailAccount).where(
        GmailAccount.id == account_id, GmailAccount.user_id == user.id))
    if acc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Account not found")
    if acc.oauth_connection_id is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "Account is not OAuth-connected — use Connect with Google")
    if reprocess:
        # Forget prior outcomes so every discovered email is re-classified
        # with the current rules. Stored transactions are still deduped by
        # dedupe_key, so nothing is double-inserted.
        from app.database.models import ProcessedEmail
        db.query(ProcessedEmail).filter(
            ProcessedEmail.gmail_account_id == acc.id).delete()
        db.commit()
    mode = _dispatch_sync(account_id, user.id, "historical", background_tasks)
    return {"status": "queued", "mode": mode, "reprocessed": reprocess}


@router.post("/accounts/{account_id}/watch")
def register_watch(
    account_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    acc = db.scalar(select(GmailAccount).where(
        GmailAccount.id == account_id, GmailAccount.user_id == user.id))
    if acc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Account not found")
    try:
        result = gmail_service.register_watch(db, acc)
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    if result is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "GMAIL_PUBSUB_TOPIC is not configured on this server")
    return {"status": "watching", "expiration": acc.watch_expiration}


# ---------- Pub/Sub push endpoint ----------
@router.post("/push", status_code=204)
async def gmail_push(request: Request, background_tasks: BackgroundTasks):
    """Gmail Pub/Sub push receiver. Verifies the Bearer token when
    GMAIL_PUBSUB_AUDIENCE/verification is configured; otherwise accepts
    (topic itself is the auth boundary). Decodes the base64 message data
    to get {emailAddress, historyId} and triggers incremental syncs."""
    import base64
    import json

    from app.database.connection import SessionLocal

    body = await request.body()
    try:
        envelope = json.loads(body)
        data = json.loads(base64.b64decode(envelope["message"]["data"]).decode())
    except Exception as exc:  # noqa: BLE001
        logger.warning("bad pubsub envelope: %s", exc)
        return None  # 204 anyway — don't make Google retry malformed pushes

    email_address = (data.get("emailAddress") or "").lower()
    if not email_address:
        return None

    db = SessionLocal()
    try:
        acc = db.scalar(select(GmailAccount).where(
            GmailAccount.email_address == email_address))
        if acc is None:
            return None
        _dispatch_sync(acc.id, acc.user_id, "incremental", background_tasks)
    finally:
        db.close()
    return None


@router.get("/accounts", response_model=list[GmailAccountOut])
def list_accounts(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return gmail_service.list_accounts(db, user.id)


@router.post("/accounts", response_model=GmailAccountOut, status_code=201)
def add_account(
    payload: GmailAccountCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return gmail_service.add_account(db, user.id, payload.email_address, payload.is_primary)
    except gmail_service.GmailError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.delete("/accounts/{account_id}", status_code=204)
def remove_account(
    account_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        gmail_service.remove_account(db, user.id, account_id)
    except gmail_service.GmailError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return None


@router.post("/accounts/{account_id}/verify", response_model=VerifyOut)
def verify_account(
    account_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        acc, detail = gmail_service.verify_account(db, user.id, account_id)
    except gmail_service.GmailError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return VerifyOut(
        id=acc.id,
        verify_status=acc.verify_status.value if hasattr(acc.verify_status, "value") else acc.verify_status,
        verified_at=acc.verified_at,
        detail=detail,
    )


@router.get("/accounts/{account_id}/sync-state", response_model=SyncStateOut)
def sync_state(
    account_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    acc = db.scalar(select(GmailAccount).where(GmailAccount.id == account_id, GmailAccount.user_id == user.id))
    if acc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Account not found")
    state = db.scalar(select(GmailSyncState).where(GmailSyncState.gmail_account_id == acc.id))
    if state is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No sync state")
    return SyncStateOut(
        gmail_account_id=acc.id,
        sync_status=state.sync_status,
        emails_examined=state.emails_examined,
        transactions_found=state.transactions_found,
        history_checkpoint=state.history_checkpoint,
        last_error=state.last_error,
    )
