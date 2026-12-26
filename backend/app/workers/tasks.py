"""Celery tasks: background Gmail scanning (manual triggers + beat polling)."""
import asyncio
import logging

from sqlalchemy import select

from app.database.connection import SessionLocal
from app.database.models import GmailAccount
from app.workers.celery_app import celery_app
from app.workers.gmail_scanner import run_scan

log = logging.getLogger("tasks")


@celery_app.task(name="app.workers.tasks.scan_account")
def scan_account(account_id: int, kind: str = "incremental") -> None:
    db = SessionLocal()
    try:
        acc = db.get(GmailAccount, account_id)
        if not acc or acc.status != "active":
            return
        asyncio.run(run_scan(acc.user_id, acc.id, kind))
    finally:
        db.close()


@celery_app.task(name="app.workers.tasks.scan_all_active")
def scan_all_active() -> None:
    """Beat task: incremental scan for every connected Gmail account."""
    db = SessionLocal()
    try:
        ids = [r[0] for r in db.execute(
            select(GmailAccount.id).where(GmailAccount.status == "active")
        ).all()]
    finally:
        db.close()
    for account_id in ids:
        scan_account.delay(account_id)
    if ids:
        log.info("dispatched incremental scans for %d account(s)", len(ids))
