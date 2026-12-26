import asyncio
import json
import logging
from datetime import datetime

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import get_settings
from app.database.connection import SessionLocal, get_db
from app.database.models import (
    GmailAccount,
    ScannedEmail,
    SyncJob,
    Transaction,
    User,
)
from app.realtime import events
from app.schemas import ProfileSummary
from app.workers.gmail_scanner import is_running

log = logging.getLogger("profile")
router = APIRouter(prefix="/api", tags=["profile"])


def _month_bounds() -> tuple[datetime, datetime]:
    now = datetime.now()
    start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if now.month == 12:
        end = start.replace(year=now.year + 1, month=1)
    else:
        end = start.replace(month=now.month + 1)
    return start, end


@router.get("/profile/summary", response_model=ProfileSummary)
def profile_summary(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    start, end = _month_bounds()
    today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)

    txns = db.scalars(select(Transaction).where(Transaction.user_id == user.id)).all()
    ok_txns = [t for t in txns if (t.status or "success") == "success"]
    month_spend = sum(float(t.amount) for t in ok_txns
                      if t.direction == "debit" and start <= t.txn_at < end)

    # Monthly income: confirmed income sources (normalized to monthly) win;
    # otherwise fall back to credits categorized as Income, then all credits.
    from app.database.models import IncomeSource
    income_srcs = db.scalars(select(IncomeSource).where(
        IncomeSource.user_id == user.id, IncomeSource.is_confirmed == True)).all()  # noqa: E712
    if income_srcs:
        mult = {"weekly": 52 / 12, "monthly": 1.0, "yearly": 1 / 12}
        month_income = sum(
            float(i.amount) * mult.get(i.frequency, 1.0)
            for i in income_srcs if i.frequency != "one-time"
        )
    else:
        income_cat = sum(float(t.amount) for t in ok_txns
                         if t.direction == "credit" and t.category == "Income"
                         and start <= t.txn_at < end)
        month_income = income_cat or sum(float(t.amount) for t in ok_txns
                                         if t.direction == "credit" and start <= t.txn_at < end)
    total_tx = len(txns)
    today_tx = sum(1 for t in txns if t.txn_at >= today_start)

    cat_totals: dict[str, float] = {}
    for t in ok_txns:
        if t.direction == "debit" and start <= t.txn_at < end:
            cat_totals[t.category] = cat_totals.get(t.category, 0.0) + float(t.amount)

    examined = db.scalar(
        select(func.count(ScannedEmail.id)).where(ScannedEmail.user_id == user.id)
    ) or 0
    with_payment = db.scalar(
        select(func.count(ScannedEmail.id)).where(
            ScannedEmail.user_id == user.id, ScannedEmail.result == "transaction")
    ) or 0
    no_payment = db.scalar(
        select(func.count(ScannedEmail.id)).where(
            ScannedEmail.user_id == user.id, ScannedEmail.result == "no_payment")
    ) or 0

    acct = db.scalar(select(GmailAccount).where(GmailAccount.user_id == user.id).limit(1))
    running = is_running(user.id)
    pct = None
    if running:
        job = db.scalar(
            select(SyncJob).where(SyncJob.user_id == user.id, SyncJob.status == "running")
            .order_by(SyncJob.id.desc()).limit(1)
        )
        if job and job.total_estimate:
            pct = round(100 * job.emails_examined / job.total_estimate, 1)

    return ProfileSummary(
        month_spend=round(month_spend, 2),
        month_income=round(month_income, 2),
        total_transactions=total_tx,
        today_transactions=today_tx,
        emails_examined=examined,
        emails_with_payment=with_payment,
        emails_no_payment=no_payment,
        gmail_connected=acct is not None and acct.status == "active",
        sync_running=running,
        sync_percent=pct,
        categories=cat_totals,
    )


@router.get("/scanned-emails")
def scanned_emails(limit: int = 50, user: User = Depends(get_current_user),
                   db: Session = Depends(get_db)):
    """Recent examined emails + outcome (no bodies stored)."""
    rows = db.scalars(
        select(ScannedEmail)
        .where(ScannedEmail.user_id == user.id)
        .order_by(ScannedEmail.id.desc())
        .limit(min(limit, 200))
    ).all()
    return [
        {
            "id": r.id,
            "subject": r.subject,
            "sender": r.sender,
            "result": r.result,
            "created_at": r.created_at.isoformat() if r.created_at else None,
        }
        for r in rows
    ]


@router.get("/sync/stream")
async def sync_stream(request: Request, token: str, db: Session = Depends(get_db)):
    """SSE endpoint for live sync/profile events. Auth via ?token= (EventSource
    cannot set headers)."""
    from app.core.security import decode_session_token
    from fastapi import HTTPException

    try:
        payload = decode_session_token(token)
        user = db.get(User, int(payload["sub"]))
    except Exception:
        raise HTTPException(401, "Invalid token")
    if not user:
        raise HTTPException(401, "User not found")
    q = events.subscribe(user.id)
    redis_task = None
    if get_settings().redis_url:
        redis_task = asyncio.create_task(events.redis_listener(user.id, q))

    async def gen():
        # initial snapshot
        db = SessionLocal()
        try:
            summary = profile_summary(user=user, db=db)
            yield f"data: {json.dumps({'event': 'snapshot', 'data': summary.model_dump()})}\n\n"
        finally:
            db.close()
        try:
            while True:
                if await request.is_disconnected():
                    break
                try:
                    payload = await asyncio.wait_for(q.get(), timeout=15)
                    yield f"data: {payload}\n\n"
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
        finally:
            events.unsubscribe(user.id, q)
            if redis_task:
                redis_task.cancel()

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
