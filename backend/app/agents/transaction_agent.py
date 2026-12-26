"""Stage 4: Granite-backed fallback extractor.

Only invoked for emails the deterministic extractor couldn't parse, and
only when Ollama is reachable. Output is normalized into the same
ExtractedTransaction shape, then flows through the same validator.
"""
import logging
from datetime import datetime

from app.agents import granite_client
from app.services.transaction_extractor import ExtractedTransaction, guess_category

logger = logging.getLogger(__name__)

VALID_CATEGORIES = {
    "Food & Dining", "Groceries", "Transport", "Shopping", "Entertainment",
    "Utilities", "Healthcare", "Travel", "Education", "Rent",
    "Bills & Subscriptions", "Transfers", "Income", "Other",
}


def extract(email_body: str, sender: str, subject: str) -> ExtractedTransaction | None:
    """Returns an ExtractedTransaction from Granite output, or None."""
    data = granite_client.extract_transaction_json(email_body, sender, subject)
    if not data:
        return None

    direction = data.get("direction")
    if direction not in ("debit", "credit"):
        direction = "debit"

    category = data.get("category")
    if category not in VALID_CATEGORIES:
        category = None

    txn_date = None
    raw_date = data.get("date")
    if isinstance(raw_date, str) and raw_date:
        try:
            txn_date = datetime.strptime(raw_date[:10], "%Y-%m-%d")
        except ValueError:
            txn_date = None

    merchant = data.get("merchant")
    if merchant and not isinstance(merchant, str):
        merchant = str(merchant)
    if merchant:
        merchant = merchant.strip()[:255] or None

    ref = data.get("transaction_ref")
    ref = str(ref).strip()[:255] if ref else None

    return ExtractedTransaction(
        amount=float(data["amount"]),
        direction=direction,
        occurred_at=txn_date,
        merchant=merchant,
        upi_ref=ref,
        account_hint=None,
        institution=None,
        app=None,
        category=category or guess_category(merchant, email_body[:500]),
    )


def _merge(regex_tx, granite_data: dict, email_body: str) -> ExtractedTransaction | None:
    """Merge a partial regex result with Granite's JSON — regex wins on
    fields it found; Granite fills merchant/date/ref/category gaps."""
    from app.services.transaction_extractor import ExtractedTransaction

    direction = regex_tx.direction if regex_tx else (granite_data.get("direction")
                                                     if granite_data.get("direction") in ("debit", "credit") else "debit")
    amount = regex_tx.amount if regex_tx else float(granite_data["amount"])

    txn_date = regex_tx.occurred_at if regex_tx else None
    if txn_date is None and isinstance(granite_data.get("date"), str):
        try:
            txn_date = datetime.strptime(granite_data["date"][:10], "%Y-%m-%d")
        except ValueError:
            txn_date = None

    merchant = (regex_tx.merchant if regex_tx else None) or granite_data.get("merchant")
    if merchant and not isinstance(merchant, str):
        merchant = str(merchant)
    merchant = merchant.strip()[:255] if merchant else None

    ref = (regex_tx.upi_ref if regex_tx else None) or granite_data.get("transaction_ref")
    ref = str(ref).strip()[:255] if ref else None

    category = (regex_tx.category if regex_tx else None) or granite_data.get("category")
    if category not in VALID_CATEGORIES:
        category = None

    return ExtractedTransaction(
        amount=amount, direction=direction, occurred_at=txn_date,
        merchant=merchant, upi_ref=ref,
        account_hint=regex_tx.account_hint if regex_tx else None,
        institution=regex_tx.institution if regex_tx else None,
        app=regex_tx.app if regex_tx else None,
        category=category or guess_category(merchant, email_body[:500]),
    )


def extract_with_fallback(email_body: str, sender: str, subject: str,
                          deterministic_result: ExtractedTransaction | None) -> tuple[ExtractedTransaction | None, str]:
    """Returns (result, source): 'regex' | 'granite' | 'regex+granite' | 'none'.

    Granite is consulted when regex found nothing, or found only a partial
    result (missing merchant or date) — it fills the gaps."""
    needs_granite = deterministic_result is None or (
        deterministic_result.merchant is None or deterministic_result.occurred_at is None)
    if not needs_granite:
        return deterministic_result, "regex"
    if not granite_client.available():
        return (deterministic_result, "regex") if deterministic_result else (None, "none")

    try:
        data = granite_client.extract_transaction_json(email_body, sender, subject)
    except granite_client.GraniteError as exc:
        logger.info("granite extraction failed: %s", exc)
        return (deterministic_result, "regex") if deterministic_result else (None, "none")
    if not data:
        return (deterministic_result, "regex") if deterministic_result else (None, "none")

    merged = _merge(deterministic_result, data, email_body)
    if merged is None:
        return (deterministic_result, "regex") if deterministic_result else (None, "none")
    source = "regex+granite" if deterministic_result else "granite"
    return merged, source
