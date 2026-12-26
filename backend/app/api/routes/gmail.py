import asyncio
import base64
import json
import logging
import secrets

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.core.encryption import encrypt
from app.core.security import decode_session_token
from app.database.connection import SessionLocal, get_db
from app.database.models import GmailAccount, User
from app.schemas import GmailAccountOut
from app.services import gmail_service
from app.workers.gmail_scanner import run_scan

log = logging.getLogger("gmail_routes")
router = APIRouter(prefix="/api/gmail", tags=["gmail"])

# short-lived CSRF-ish state: state -> {"user_id": int, "verifier": str|None}
# (in-memory; fine for single instance)
_pending_states: dict[str, dict] = {}


def _owned_account(db: Session, user: User, account_id: int) -> GmailAccount:
    acc = db.get(GmailAccount, account_id)
    if not acc or acc.user_id != user.id:
        raise HTTPException(404, "Gmail account not found")
    return acc


@router.get("/accounts", response_model=list[GmailAccountOut])
def list_accounts(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(GmailAccount).where(GmailAccount.user_id == user.id)).all()
    return [GmailAccountOut.model_validate(a) for a in rows]


@router.get("/auth-url")
def gmail_auth_url(user: User = Depends(get_current_user)):
    """Start the Gmail OAuth flow. Google itself enforces the OAuth consent
    screen's test-user list, so non-approved accounts are refused by Google."""
    state = secrets.token_urlsafe(24)
    url, verifier = gmail_service.auth_url(state)
    _pending_states[state] = {"user_id": user.id, "verifier": verifier}
    return {"auth_url": url}


@router.get("/callback")
def gmail_callback(request: Request, code: str, state: str):
    pending = _pending_states.pop(state, None)
    if pending is None:
        return RedirectResponse("/profile.html?gmail_error=invalid_state")
    user_id = pending["user_id"]
    db = SessionLocal()
    try:
        creds, info = gmail_service.exchange_code(code, pending.get("verifier"))
        email_addr = info["email"]
        refresh = creds.refresh_token
        if not refresh:
            return RedirectResponse("/profile.html?gmail_error=no_refresh_token")
        acc = db.scalar(
            select(GmailAccount).where(
                GmailAccount.user_id == user_id, GmailAccount.gmail_address == email_addr
            )
        )
        if not acc:
            acc = GmailAccount(user_id=user_id, gmail_address=email_addr)
            db.add(acc)
        acc.encrypted_refresh_token = encrypt(refresh)
        acc.scopes = " ".join(creds.scopes or gmail_service.SCOPES)
        acc.history_id = info.get("historyId")
        acc.status = "active"
        acc.sync_status = "idle"
        acc.error = None
        db.commit()
        acc_id = acc.id
    except Exception as e:
        log.exception("Gmail OAuth callback failed")
        db.close()
        return RedirectResponse(f"/profile.html?gmail_error={str(e)[:80]}")
    db.close()
    return RedirectResponse(f"/profile.html?gmail_connected=1&account_id={acc_id}")


def _enqueue_scan(user_id: int, account_id: int, background: BackgroundTasks | None = None,
                  kind: str = "history") -> None:
    """Dispatch a scan: Celery when configured, else in-process background task."""
    if get_settings().use_celery:
        try:
            from app.workers.tasks import scan_account
            scan_account.delay(account_id, kind)
            return
        except Exception as e:
            log.warning("celery dispatch failed, falling back to background task: %s", e)
    if background is not None:
        background.add_task(run_scan, user_id, account_id, kind)
    else:
        # webhook path has no BackgroundTasks-friendly loop; run inline via thread
        import threading
        threading.Thread(target=lambda: asyncio.run(run_scan(user_id, account_id, kind)),
                         daemon=True).start()


@router.post("/accounts/{account_id}/scan", status_code=202)
def trigger_scan(
    account_id: int,
    background: BackgroundTasks,
    full: bool = False,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """full=true → backfill the whole history window (ignores last_scan_at);
    already-scanned message IDs are skipped cheaply via scanned_emails."""
    acc = _owned_account(db, user, account_id)
    if acc.sync_status == "running":
        return {"status": "already_running"}
    _enqueue_scan(user.id, acc.id, background, "backfill" if full else "history")
    return {"status": "started"}


@router.post("/accounts/{account_id}/watch")
def start_gmail_watch(
    account_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Register a Gmail push watch → Pub/Sub topic (requires GMAIL_PUBSUB_TOPIC)."""
    topic = get_settings().gmail_pubsub_topic
    if not topic:
        raise HTTPException(400, "GMAIL_PUBSUB_TOPIC is not configured")
    acc = _owned_account(db, user, account_id)
    creds = gmail_service.credentials_from(acc.encrypted_refresh_token, acc.scopes)
    service = gmail_service.service_for(creds)
    try:
        resp = gmail_service.start_watch(service, topic)
    except Exception as e:
        log.exception("gmail watch failed")
        raise HTTPException(502, f"Gmail watch failed: {e}")
    if resp.get("historyId"):
        acc.history_id = str(resp["historyId"])
    db.commit()
    return {"ok": True, "history_id": resp.get("historyId"),
            "expiration": resp.get("expiration")}


@router.post("/webhook")
async def gmail_webhook(request: Request):
    """Pub/Sub push endpoint. Configure the subscription to POST here with
    ?token=<GMAIL_WEBHOOK_TOKEN>. Body: {"message": {"data": <base64>}}."""
    s = get_settings()
    if not s.gmail_webhook_token:
        raise HTTPException(503, "Webhook not configured (GMAIL_WEBHOOK_TOKEN unset)")
    if request.query_params.get("token") != s.gmail_webhook_token:
        raise HTTPException(403, "Invalid webhook token")
    try:
        body = await request.json()
        data = json.loads(base64.b64decode(body["message"]["data"]).decode())
    except Exception:
        # malformed/keep-alive ping — ack anyway so Pub/Sub doesn't retry forever
        return {"ok": True}
    email_addr = data.get("emailAddress")
    if not email_addr:
        return {"ok": True}
    db = SessionLocal()
    try:
        acc = db.scalar(select(GmailAccount).where(
            GmailAccount.gmail_address == email_addr,
            GmailAccount.status == "active",
        ))
        if not acc:
            return {"ok": True}
        if data.get("historyId"):
            acc.history_id = str(data["historyId"])
            db.commit()
        acc_id, user_id = acc.id, acc.user_id
    finally:
        db.close()
    _enqueue_scan(user_id, acc_id, kind="incremental")
    return {"ok": True}


@router.delete("/accounts/{account_id}", status_code=204)
def disconnect_account(
    account_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    acc = _owned_account(db, user, account_id)
    acc.status = "revoked"
    acc.encrypted_refresh_token = ""
    acc.sync_status = "idle"
    db.commit()
