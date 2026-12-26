"""Email processing pipeline — the 6 stages from the Phase 2 plan:

  1. Discovery   — Gmail search queries yield candidate message ids
  2. Classify    — deterministic heuristics label txn / bill / noise
  3. Extract     — regex extractor first, Granite (Ollama) as fallback
  4. Agent       — (granite_client, invoked from stage 3 fallback)
  5. Validate    — sanity checks + dedupe_key uniqueness
  6. Store       — persist Transaction rows; record ProcessedEmail outcome

Bodies are held in memory only and never persisted. Progress is reported
through a callback so callers (Celery tasks, BackgroundTasks) can publish
SSE events.
"""
import logging
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import transaction_agent
from app.core.config import get_settings
from app.database.connection import SessionLocal
from app.database.models import (
    GmailAccount,
    GmailSyncState,
    PaymentApp,
    ProcessedEmail,
    Transaction,
    TransactionDirection,
    TransactionSource,
    TransactionStatus,
    User,
)
from app.services import email_classifier, gmail_client, gmail_service
from app.services.transaction_extractor import extract_transaction
from app.services.transaction_validator import already_exists, validate

logger = logging.getLogger(__name__)


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _is_processed(db: Session, account_id: int, message_id: str) -> bool:
    return db.scalar(
        select(ProcessedEmail.id).where(
            ProcessedEmail.gmail_account_id == account_id,
            ProcessedEmail.message_id == message_id,
        ).limit(1)
    ) is not None


def _mark_processed(db: Session, account_id: int, message_id: str, outcome: str) -> None:
    db.add(ProcessedEmail(gmail_account_id=account_id, message_id=message_id, outcome=outcome))


def _match_payment_app(db: Session, user_id: int, app_name: str | None) -> int | None:
    if not app_name:
        return None
    app = db.scalar(select(PaymentApp).where(
        PaymentApp.user_id == user_id, PaymentApp.name.ilike(f"%{app_name}%"),
        PaymentApp.is_active.is_(True),
    ).limit(1))
    return app.id if app else None


def process_message(db: Session, account: GmailAccount, token: str,
                    message_id: str, query: str,
                    stats: dict) -> str:
    """Run one message through stages 2-6. Returns the outcome string."""
    if _is_processed(db, account.id, message_id):
        return "duplicate"

    stats["examined"] += 1
    try:
        meta = gmail_client.get_message(token, message_id, format="metadata")
    except gmail_client.GmailAPIError as exc:
        logger.warning("metadata fetch failed for %s: %s", message_id, exc)
        return "failed"

    candidate = email_classifier.build_candidate(meta, account.id, query)
    # Always fetch the body: discovery queries pre-filter to financial-ish
    # mail, and vague subjects ("You have a new alert") hide amounts that
    # only appear in the body. Bodies stay in memory, never persisted.
    try:
        body = gmail_client.get_body_text(token, message_id)
    except gmail_client.GmailAPIError:
        body = ""
    candidate.body = body

    kind = email_classifier.classify_email(candidate)
    if kind == "noise":
        _mark_processed(db, account.id, message_id, "noise")
        return "noise"

    # ---- stage 3+4: extraction (regex, then Granite fallback) ----
    extracted, source = transaction_agent.extract_with_fallback(
        body, candidate.sender, candidate.subject, extract_transaction(body, candidate.sender))
    if extracted is None:
        _mark_processed(db, account.id, message_id, "noise")
        return "noise"

    # ---- stage 5: validation + dedupe ----
    received = None
    if candidate.received_at:
        try:
            from email.utils import parsedate_to_datetime
            received = parsedate_to_datetime(candidate.received_at)
        except (TypeError, ValueError):
            received = None
    result = validate(message_id, extracted, received)
    if not result.ok or result.transaction is None:
        _mark_processed(db, account.id, message_id, "failed")
        return "failed"

    vt = result.transaction
    if already_exists(db, account.user_id, vt.dedupe_key):
        _mark_processed(db, account.id, message_id, "duplicate")
        return "duplicate"

    # ---- stage 6: store ----
    txn = Transaction(
        user_id=account.user_id,
        gmail_account_id=account.id,
        payment_app_id=_match_payment_app(db, account.user_id, vt.app),
        dedupe_key=vt.dedupe_key,
        source=TransactionSource.gmail,
        source_message_id=message_id,
        merchant=vt.merchant,
        description=vt.description,
        amount=Decimal(str(vt.amount)),
        currency="INR",
        txn_date=vt.txn_date,
        direction=TransactionDirection(vt.direction),
        status=TransactionStatus(vt.status if vt.status in ("confirmed", "uncertain") else "uncertain"),
        transaction_ref=vt.transaction_ref,
        payment_method=vt.app,
        category=vt.category or "Other",
        predicted_category=vt.category,
        classification_source=source,
        is_income_candidate=(vt.direction == "credit"),
    )
    db.add(txn)
    _mark_processed(db, account.id, message_id, "transaction")
    stats["transactions"] += 1
    return "transaction"


def run_sync(db: Session, account: GmailAccount, *,
             job_type: str = "historical",
             progress_cb=None) -> dict:
    """Full sync for one Gmail account. `progress_cb(stats_dict)` is invoked
    periodically so callers can publish events. Returns final stats."""
    settings = get_settings()
    stats = {"examined": 0, "transactions": 0, "duplicates": 0,
             "noise": 0, "failed": 0, "total": 0, "current": 0,
             "phase": "processing", "processed_message_ids": []}

    def refresh_token_cb() -> str | None:
        """Called by gmail_client on 401 to refresh and return a new token."""
        nonlocal token
        try:
            token = gmail_service.get_access_token(db, account)
            logger.info("gmail token refreshed during sync for account %s", account.id)
            return token
        except Exception as exc:  # noqa: BLE001
            logger.warning("token refresh failed during sync: %s", exc)
            return None

    from app.services import gmail_client
    gmail_client.set_token_refresh_callback(refresh_token_cb)

    token = gmail_service.get_access_token(db, account)
    state = gmail_service.get_sync_state(db, account.id)
    if state is None:
        state = GmailSyncState(gmail_account_id=account.id)
        db.add(state)
        db.flush()

    if job_type == "incremental" and account.history_id:
        # History-based incremental: only new messages since last checkpoint.
        message_ids = _incremental_ids(token, account.history_id, stats)
    else:
        # Historical: use targeted Gmail API query (Layer 1)
        message_ids = list(gmail_client.discover_message_ids(
            token, email_classifier.DISCOVERY_QUERIES, settings.sync_max_results,
            page_size=settings.sync_batch_size))

    stats["total"] = len(message_ids)
    stats["phase"] = "processing"
    if progress_cb:
        progress_cb(dict(stats))

    for i, (mid, query) in enumerate(message_ids):
        outcome = process_message(db, account, token, mid, query, stats)
        stats[outcome] = stats.get(outcome, 0) + 1
        stats["processed_message_ids"].append(mid)
        stats["current"] = i + 1
        if (i + 1) % settings.sync_batch_size == 0:
            db.commit()
            if progress_cb:
                progress_cb(dict(stats))

    # Update checkpoint + account state.
    try:
        new_history = gmail_client.get_history_id(token)
        if new_history:
            account.history_id = new_history
            state.history_checkpoint = new_history
    except gmail_client.GmailAPIError:
        pass

    account.last_synced_at = _utcnow()
    account.status = account.status  # unchanged unless token path set it
    state.sync_status = "COMPLETED"
    state.emails_examined += stats["examined"]
    state.transactions_found += stats["transactions"]
    state.last_error = None
    db.commit()

    # Phase 3: propose recurring bills from the newly synced transactions.
    try:
        from app.services.recurring_detection import detect_recurring
        stats["recurring"] = detect_recurring(db, account.user_id)
    except Exception as exc:  # noqa: BLE001 — detection must never fail a sync
        logger.warning("recurring detection failed: %s", exc)

    if progress_cb:
        progress_cb({**stats, "phase": "completed"})

    gmail_client.set_token_refresh_callback(None)
    return stats


def _incremental_ids(token: str, start_history_id: str, stats: dict) -> list[tuple[str, str]]:
    """Fetch message ids added since the stored history id."""
    out: list[tuple[str, str]] = []
    page_token = None
    try:
        while True:
            params = {"startHistoryId": start_history_id, "maxResults": 500,
                      "historyTypes": "messageAdded"}
            if page_token:
                params["pageToken"] = page_token
            data = gmail_client._request(token, "GET", "/history", params=params)
            for h in data.get("history", []):
                for added in h.get("messagesAdded", []):
                    mid = added.get("message", {}).get("id")
                    if mid:
                        out.append((mid, "history"))
            page_token = data.get("nextPageToken")
            if not page_token:
                break
    except gmail_client.GmailAPIError as exc:
        # 404 = history id expired → caller should fall back to discovery.
        if exc.status == 404:
            return list(gmail_client.discover_message_ids(
                token, email_classifier.DISCOVERY_QUERIES,
                get_settings().sync_max_results))
        raise
    return out


def run_sync_for_account(account_id: int, job_type: str = "historical",
                         user_id: int | None = None) -> dict:
    """Celery/background-task entry point: opens its own DB session."""
    from app.realtime import events

    db = SessionLocal()
    try:
        account = db.get(GmailAccount, account_id)
        if account is None:
            return {"error": "account not found"}
        if user_id is not None and account.user_id != user_id:
            return {"error": "forbidden"}
        uid = account.user_id
        state = gmail_service.get_sync_state(db, account.id)
        if state:
            state.sync_status = "RUNNING"
            db.commit()

        # Profile status lifecycle: INITIAL -> SYNCING -> ACTIVE (or back).
        user = db.get(User, uid)
        if user is not None and user.profile_status == "INITIAL":
            user.profile_status = "SYNCING"
            db.commit()
        events.publish_event(uid, "sync_started", {"gmail_account_id": account.id})

        last_emit = {"n": 0}

        def progress(stats: dict) -> None:
            # Throttle: emit at most every batch, plus phase transitions.
            n = stats.get("current", 0)
            if n - last_emit["n"] >= get_settings().sync_batch_size or stats.get("phase") == "completed":
                last_emit["n"] = n
                events.publish_sync_progress(uid, account.id, stats)

        try:
            result = run_sync(db, account, job_type=job_type, progress_cb=progress)
        except gmail_client.GmailAPIError as exc:
            from app.database.models import GmailAccountStatus
            account.status = GmailAccountStatus.needs_attention
            if state:
                state.sync_status = "FAILED"
                state.last_error = str(exc)[:500]
            account.last_error = str(exc)[:500]
            if user is not None:
                user.profile_status = "ACTIVE" if state and state.transactions_found else "INITIAL"
            db.commit()
            events.publish_event(uid, "sync_failed", {"error": str(exc)[:200]})
            return {"error": str(exc)}
        except Exception as exc:  # noqa: BLE001
            logger.exception("sync crashed for account %s", account_id)
            if state:
                state.sync_status = "FAILED"
                state.last_error = str(exc)[:500]
            db.commit()
            events.publish_event(uid, "sync_failed", {"error": str(exc)[:200]})
            raise

        if user is not None:
            user.profile_status = "ACTIVE" if result.get("transactions") else user.profile_status
            db.commit()
        events.publish_event(uid, "transactions_updated", {
            "gmail_account_id": account.id,
            "transactions": result.get("transactions", 0),
            "examined": result.get("examined", 0),
        })
        events.publish_event(uid, "sync_completed", {
            "gmail_account_id": account.id,
            **{k: result.get(k) for k in ("examined", "transactions", "duplicates", "noise", "failed", "recurring")},
        })
        # Push a fresh profile snapshot so dashboards repaint immediately.
        from app.services.profile_service import profile_summary
        snap = profile_summary(db, uid)
        snap["profile_status"] = user.profile_status if user else "INITIAL"
        events.publish_event(uid, "profile_updated", snap)
        return result
    finally:
        db.close()
