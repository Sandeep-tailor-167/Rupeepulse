"""Celery tasks: Gmail sync (historical + incremental) and watch renewal."""
import logging

from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(bind=True, max_retries=3, default_retry_delay=60)
def sync_gmail_account(self, gmail_account_id: int, user_id: int, job_type: str = "historical"):
    """Run the email pipeline for one Gmail account. Publishes progress to
    Redis channel rp:user:{user_id} for SSE fan-out."""
    from app.services import email_pipeline
    from app.realtime import events

    def progress(stats: dict):
        events.publish_sync_progress(user_id, gmail_account_id, stats)

    # email_pipeline.run_sync accepts progress_cb; wrap via run_sync_for_account
    # variant that threads the callback through.
    try:
        result = _run_with_progress(gmail_account_id, user_id, job_type, progress)
    except Exception as exc:  # noqa: BLE001 — retry transient failures
        logger.exception("gmail sync failed for account %s", gmail_account_id)
        events.publish_sync_progress(user_id, gmail_account_id,
                                     {"phase": "failed", "error": str(exc)[:300]})
        raise self.retry(exc=exc)

    events.publish_sync_progress(user_id, gmail_account_id,
                                 {"phase": "completed", **(result or {})})
    events.publish_event(user_id, "transactions_updated", {})
    return result


def _run_with_progress(account_id: int, user_id: int, job_type: str, cb):
    """Like email_pipeline.run_sync_for_account but with progress callback."""
    from app.database.connection import SessionLocal
    from app.database.models import GmailAccount, GmailAccountStatus, GmailSyncState
    from app.services import email_pipeline, gmail_service
    from app.services import gmail_client

    db = SessionLocal()
    try:
        account = db.get(GmailAccount, account_id)
        if account is None or account.user_id != user_id:
            return {"error": "account not found"}
        state = gmail_service.get_sync_state(db, account.id)
        if state:
            state.sync_status = "RUNNING"
            db.commit()
        try:
            return email_pipeline.run_sync(db, account, job_type=job_type, progress_cb=cb)
        except gmail_client.GmailAPIError as exc:
            account.status = GmailAccountStatus.needs_attention
            if state:
                state.sync_status = "FAILED"
                state.last_error = str(exc)[:500]
            account.last_error = str(exc)[:500]
            db.commit()
            raise
    finally:
        db.close()


@celery_app.task
def renew_watches():
    """Daily task: re-register Gmail watches before expiration (7 days)."""
    from app.core.config import get_settings
    if not get_settings().gmail_pubsub_topic:
        return {"skipped": "no pubsub topic"}
    from app.database.connection import SessionLocal
    from app.database.models import GmailAccount, GmailAccountStatus
    from app.services import gmail_service
    from datetime import datetime, timedelta, timezone

    db = SessionLocal()
    renewed, failed = 0, 0
    try:
        accounts = db.query(GmailAccount).filter(
            GmailAccount.status == GmailAccountStatus.active,
            GmailAccount.oauth_connection_id.isnot(None),
        ).all()
        horizon = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=2)
        for acc in accounts:
            if acc.watch_expiration and acc.watch_expiration > horizon:
                continue
            try:
                gmail_service.register_watch(db, acc)
                renewed += 1
            except Exception as exc:  # noqa: BLE001
                logger.warning("watch renewal failed for %s: %s", acc.id, exc)
                failed += 1
        return {"renewed": renewed, "failed": failed}
    finally:
        db.close()
