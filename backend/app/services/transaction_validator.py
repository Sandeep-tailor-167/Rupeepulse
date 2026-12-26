"""Stage 5: validation and deduplication of extracted transactions.

A candidate is only stored when it passes sanity checks. Dedupe uses a
stable key (gmail message id + upi/bank ref) enforced by the
transactions.dedupe_key unique constraint.
"""
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import Transaction
from app.services.transaction_extractor import ExtractedTransaction

MAX_AMOUNT = 10_000_000        # ₹1 crore sanity cap
MAX_AGE_DAYS = 400             # ignore ancient alerts on first sync
MIN_AMOUNT = 0.01


@dataclass
class ValidationResult:
    ok: bool
    reason: str = ""
    transaction: "ValidatedTransaction | None" = None


@dataclass
class ValidatedTransaction:
    amount: float
    direction: str
    txn_date: date
    merchant: str | None
    description: str | None
    transaction_ref: str | None
    dedupe_key: str
    account_hint: str | None
    institution: str | None
    app: str | None
    category: str | None
    status: str  # confirmed | uncertain


def build_dedupe_key(message_id: str, extracted: ExtractedTransaction) -> str:
    """Stable per-(message, transaction) key. Falls back to message id when
    no bank ref exists — a single alert = a single transaction."""
    ref = extracted.upi_ref or ""
    return f"gmail:{message_id}:{ref}" if ref else f"gmail:{message_id}"


def validate(message_id: str, extracted: ExtractedTransaction,
             received_at: datetime | None = None) -> ValidationResult:
    if extracted.amount < MIN_AMOUNT or extracted.amount > MAX_AMOUNT:
        return ValidationResult(False, f"amount out of range: {extracted.amount}")

    txn_dt = extracted.occurred_at or received_at
    if txn_dt is None:
        txn_dt = datetime.utcnow()
    txn_date = txn_dt.date() if isinstance(txn_dt, datetime) else txn_dt
    if txn_date > date.today() + timedelta(days=1):
        txn_date = date.today()
    if txn_date < date.today() - timedelta(days=MAX_AGE_DAYS):
        return ValidationResult(False, f"transaction too old: {txn_date}")

    direction = extracted.direction if extracted.direction in ("debit", "credit") else "debit"
    status = "confirmed"

    # Merchant sanity: a real merchant is a name, not a sentence. Marketing
    # mail often leaks phrases like "get all of the benefits provided by
    # 30 GB" into the merchant slot — drop those to 'uncertain'.
    merchant = extracted.merchant
    if merchant:
        words = merchant.split()
        if len(words) > 5 or ". " in merchant or merchant.endswith("."):
            merchant = None

    # No merchant, no ref, and vague subject → mark uncertain rather than drop.
    if not merchant and not extracted.upi_ref:
        status = "uncertain"

    dedupe_key = build_dedupe_key(message_id, extracted)
    description = " ".join(filter(None, [
        extracted.institution and f"via {extracted.institution}",
        extracted.app,
    ])) or None

    return ValidationResult(True, transaction=ValidatedTransaction(
        amount=extracted.amount,
        direction=direction,
        txn_date=txn_date,
        merchant=merchant,
        description=description,
        transaction_ref=extracted.upi_ref,
        dedupe_key=dedupe_key,
        account_hint=extracted.account_hint,
        institution=extracted.institution,
        app=extracted.app,
        category=extracted.category,
        status=status,
    ))


def already_exists(db: Session, user_id: int, dedupe_key: str) -> bool:
    return db.scalar(
        select(Transaction.id).where(
            Transaction.user_id == user_id,
            Transaction.dedupe_key == dedupe_key,
        ).limit(1)
    ) is not None
