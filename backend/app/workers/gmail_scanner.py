"""Checkpointed Gmail scan engine.

Backfill: first run scans HISTORY_MONTHS months; later runs resume from
last_scan_at. Scanned message IDs are deduped in `scanned_emails`, so
boundary-day rescans are cheap.
"""
import asyncio
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.database.connection import SessionLocal
from app.database.models import (
    GmailAccount,
    ScannedEmail,
    SyncJob,
    Transaction,
    User,
)
from app.realtime import events
from app.services import gmail_service
from app.services.category_service import suggest_category, validate_candidate
from app.services.email_classifier import classify
from app.services.transaction_extractor import extract_transaction

log = logging.getLogger("scanner")

# Maximum-recall query: (any payment/document/method keyword) AND (currency or
# transaction-ID marker), searched in:anywhere (incl. Spam/Trash/Promotions).
# The classifier + Ollama extractor do the real filtering downstream.
_KEYWORDS = [
    # actions & states
    "paid", "payment", "received", "debited", "credited", "charged", "billed",
    "settled", "cleared", "completed", "authorized", "captured", "pending",
    "declined", "failed", "bounced", "reversed", "refunded", "refund",
    "chargeback", "dispute", "voided", "cancelled", "overdue", "due",
    # documents
    "invoice", "receipt", "bill", "statement", "voucher", "slip",
    "purchase order", "order confirmation", "renewal notice", "dunning",
    # money & math
    "total", "subtotal", "amount", "balance", "fee", "surcharge", "tax",
    "gst", "vat", "tds", "discount", "coupon", "promo", "cashback", "reward",
    # rails: cards & banking
    "card", "visa", "mastercard", "amex", "rupay", "bank transfer", "wire",
    "ach", "sepa", "neft", "rtgs", "imps", "mandate", "auto-debit", "autopay",
    "standing instruction", "emi", "bnpl",
    # wallets & UPI + gateways
    "upi", "vpa", "qr", "wallet", "netbanking", "pay later", "stripe",
    "paypal", "razorpay", "cashfree", "payu", "instamojo", "phonepe", "gpay",
    "paytm", "bhim", "shopify", "apple pay", "google pay",
    # reference IDs
    "transaction id", "txn id", "utr", "rrn", "reference no", "order id",
    "approval code", "auth code", "subscription id",
]
_MARKERS = [
    "₹", "INR", "Rs.", "Rs", "rupees", "$", "USD", "€", "EUR", "£", "GBP",
    "transaction id", "txn id", "utr", "rrn", "order id", "invoice #",
    "receipt #", "ref #", "approval code", "auth code",
]


def _or(terms: list[str]) -> str:
    return "(" + " OR ".join(f'"{t}"' if " " in t else t for t in terms) + ")"


GMAIL_QUERY = (
    "in:anywhere " + _or(_KEYWORDS) + " " + _or(_MARKERS) +
    ' -unsubscribe -newsletter -"login OTP" -"one time password" -"password reset"'
)

_running: set[int] = set()


def is_running(user_id: int) -> bool:
    return user_id in _running


def _header(msg: dict, name: str) -> str:
    for h in msg.get("payload", {}).get("headers", []):
        if h["name"].lower() == name.lower():
            return h["value"]
    return ""


def _build_query(account: GmailAccount, full: bool = False) -> str:
    s = get_settings()
    parts = [GMAIL_QUERY]
    if account.last_scan_at and not full:
        d = account.last_scan_at.date()
    else:
        d = (datetime.now(timezone.utc) - timedelta(days=30 * s.history_months)).date()
    parts.append(f"after:{d.strftime('%Y/%m/%d')}")
    return " ".join(parts)


def _parse_internal_date(msg: dict) -> datetime | None:
    ts = msg.get("internalDate")
    if ts:
        try:
            return datetime.fromtimestamp(int(ts) / 1000)
        except Exception:
            pass
    return None


def _already_scanned(db: Session, account_id: int, msg_id: str) -> bool:
    return db.scalar(
        select(ScannedEmail.id).where(
            ScannedEmail.gmail_account_id == account_id,
            ScannedEmail.gmail_message_id == msg_id,
        )
    ) is not None


def _save_transaction(db: Session, user_id: int, account_id: int, ext, msg_id: str,
                      source: str, subject: str, sender: str) -> Transaction | None:
    """Validate + dedupe + persist. Returns Transaction or None."""
    val = validate_candidate(ext.amount, ext.txn_at, ext.direction)
    if not val.ok:
        return None

    # dedupe by tx_ref (when present) or gmail message id
    if ext.tx_ref:
        dup = db.scalar(
            select(Transaction.id).where(
                Transaction.user_id == user_id,
                Transaction.tx_ref == ext.tx_ref,
                Transaction.amount == ext.amount,
            ).limit(1)
        )
        if dup:
            return None
    else:
        dup = db.scalar(
            select(Transaction.id).where(
                Transaction.user_id == user_id,
                Transaction.gmail_message_id == msg_id,
            ).limit(1)
        )
        if dup:
            return None

    text_for_cat = " ".join(filter(None, [ext.merchant, ext.counterparty, subject, sender]))
    category = ext.category if ext.category in {
        "Food", "Travel", "Shopping", "Bills", "Subscriptions", "Education",
        "Healthcare", "Entertainment", "Rent", "Transfers", "Income", "Other",
    } else suggest_category(text_for_cat + " " + subject, ext.direction)

    txn = Transaction(
        user_id=user_id,
        gmail_account_id=account_id,
        source=source,
        direction=ext.direction,
        amount=ext.amount,
        merchant=ext.merchant,
        counterparty=ext.counterparty,
        category=category,
        predicted_category=category,
        payment_app=ext.payment_app,
        tx_ref=ext.tx_ref,
        status=ext.status,
        balance_after=ext.balance_after,
        txn_at=ext.txn_at,
        verified=True,
        gmail_message_id=msg_id,
    )
    db.add(txn)
    return txn


async def process_message(db: Session, user_id: int, account_id: int,
                          service, msg_id: str, source: str = "gmail") -> str:
    """Process one Gmail message. Returns result tag for scanned_emails."""
    if _already_scanned(db, account_id, msg_id):
        return "skipped"
    try:
        msg = gmail_service.get_message(service, msg_id, fmt="full")
    except Exception as e:
        log.warning("fetch failed %s: %s", msg_id, e)
        return "error"

    headers = gmail_service.extract_headers(msg)
    sender = headers.get("from", "")
    subject = headers.get("subject", "")
    fallback_date = _parse_internal_date(msg)
    body = gmail_service.extract_body_text(msg)

    cls = classify(sender, subject, body)
    if not cls.is_candidate:
        db.add(ScannedEmail(user_id=user_id, gmail_account_id=account_id,
                            gmail_message_id=msg_id, subject=subject[:512],
                            sender=sender[:255], result="skipped"))
        db.commit()
        return "skipped"

    ext = await extract_transaction(subject, body, sender, fallback_date)
    if not ext.is_transaction:
        db.add(ScannedEmail(user_id=user_id, gmail_account_id=account_id,
                            gmail_message_id=msg_id, subject=subject[:512],
                            sender=sender[:255], result="no_payment"))
        db.commit()
        events.publish(user_id, "email_processed", {"result": "no_payment", "subject": subject[:120]})
        return "no_payment"

    txn = _save_transaction(db, user_id, account_id, ext, msg_id, source, subject, sender)
    if txn:
        db.commit()
        events.publish(user_id, "transaction_discovered", {
            "id": txn.id, "amount": float(txn.amount), "direction": txn.direction,
            "merchant": txn.merchant, "category": txn.category,
            "txn_at": txn.txn_at.isoformat() if txn.txn_at else None,
        })
        result = "transaction"
    else:
        db.commit()
        result = "no_payment"  # candidate but incomplete/duplicate -> treat as no usable payment

    db.add(ScannedEmail(user_id=user_id, gmail_account_id=account_id,
                        gmail_message_id=msg_id, subject=subject[:512],
                        sender=sender[:255], result=result))
    db.commit()
    return result


async def run_scan(user_id: int, gmail_account_id: int, kind: str = "history") -> None:
    if user_id in _running:
        return
    _running.add(user_id)
    s = get_settings()
    db = SessionLocal()
    job: SyncJob | None = None
    account: GmailAccount | None = None
    try:
        account = db.get(GmailAccount, gmail_account_id)
        user = db.get(User, user_id)
        if not account or not user or account.user_id != user_id:
            return
        account.sync_status = "running"
        db.commit()

        job = SyncJob(user_id=user_id, gmail_account_id=gmail_account_id, kind=kind)
        db.add(job)
        db.commit()
        events.publish(user_id, "sync_started", {"job_id": job.id, "kind": kind})

        creds = gmail_service.credentials_from(account.encrypted_refresh_token, account.scopes)
        service = gmail_service.service_for(creds)

        scan_started_at = datetime.now(timezone.utc)
        query = _build_query(account, full=(kind == "backfill"))
        msg_ids = gmail_service.list_message_ids(service, query, max_results=s.max_messages_per_run)
        job.total_estimate = len(msg_ids)
        db.commit()

        examined = found = 0
        for i, msg_id in enumerate(msg_ids):
            result = await process_message(db, user_id, account.id, service, msg_id)
            examined += 1
            if result == "transaction":
                found += 1
            job.emails_examined = examined
            job.transactions_found = found
            if i % 10 == 0:
                db.commit()
                events.publish(user_id, "email_processed", {
                    "examined": examined, "total": len(msg_ids),
                    "found": found, "percent": round(100 * examined / max(len(msg_ids), 1), 1),
                })
            await asyncio.sleep(0.05)  # gentle rate limiting

        # checkpoint: everything up to scan start is covered
        account.last_scan_at = scan_started_at.replace(tzinfo=None)
        account.last_sync_at = scan_started_at.replace(tzinfo=None)
        account.sync_status = "idle"
        account.error = None
        if service is not None:
            try:
                profile = service.users().getProfile(userId="me").execute()
                account.history_id = profile.get("historyId")
            except Exception:
                pass
        job.status = "completed"
        job.finished_at = datetime.now(timezone.utc)
        db.commit()
        events.publish(user_id, "profile_updated", {"examined": examined, "found": found})
        events.publish(user_id, "sync_completed", {
            "examined": examined, "found": found, "job_id": job.id,
        })
    except Exception as e:
        log.exception("scan failed for user %s", user_id)
        if account:
            account.sync_status = "failed"
            account.error = str(e)[:1000]
        if job:
            job.status = "failed"
            job.error = str(e)[:1000]
            job.finished_at = datetime.now(timezone.utc)
        db.commit()
        events.publish(user_id, "sync_warning", {"error": str(e)[:300]})
    finally:
        db.close()
        _running.discard(user_id)
