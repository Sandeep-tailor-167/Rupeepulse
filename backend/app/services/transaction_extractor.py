"""Layer-3/4 extraction: deterministic templates first, Ollama fallback."""
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.services.ollama_service import extract_with_llm

AMOUNT_RE = re.compile(r"(?:Rs\.?|INR|₹)\s*([\d,]+(?:\.\d{1,2})?)", re.I)
DATE_PATTERNS = [
    re.compile(r"(\d{1,2}\s+(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\s+\d{4})", re.I),
    re.compile(r"(\d{1,2}[/-]\d{1,2}[/-]\d{2,4})"),
    re.compile(r"(\d{4}-\d{2}-\d{2})"),
]
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1
)}

UTR_RE = re.compile(r"\bUTR\s*[:|]?\s*([A-Za-z0-9]{8,})", re.I)
TXID_RE = re.compile(r"(?:Transaction\s*ID|Txn\s*ID|Ref\s*(?:No|Number)?|UTR)\s*[:|]?\s*([A-Za-z0-9\-_]{6,})", re.I)
BALANCE_RE = re.compile(
    r"(?:Updated\s+Balance|Available\s+Balance|Balance)\s*[:|]?\s*(?:Rs\.?|INR|₹)?\s*([\d,]+(?:\.\d{1,2})?)",
    re.I,
)
STATUS_RE = re.compile(
    r"\b(failed|declined|unsuccessful|did\s+not\s+go\s+through|could\s+not\s+be\s+(?:processed|completed)|"
    r"transaction\s+(?:could\s+not|was\s+not|has\s+been\s+reversed))\b",
    re.I,
)
PENDING_RE = re.compile(r"\b(pending|processing|initiated|awaiting)\b", re.I)


@dataclass
class Extraction:
    is_transaction: bool
    amount: float | None = None
    direction: str | None = None
    merchant: str | None = None
    counterparty: str | None = None
    txn_at: datetime | None = None
    tx_ref: str | None = None
    payment_app: str | None = None
    balance_after: float | None = None
    status: str = "success"
    category: str = "Other"
    method: str = "none"  # template|llm|none
    raw: dict[str, Any] = field(default_factory=dict)


def _parse_amount(s: str) -> float | None:
    try:
        return float(s.replace(",", ""))
    except (ValueError, TypeError):
        return None


def _parse_date(text: str, fallback: datetime | None) -> datetime | None:
    for pat in DATE_PATTERNS:
        m = pat.search(text)
        if not m:
            continue
        raw = m.group(1).strip()
        for fmt in ("%d %b %Y", "%d %B %Y", "%d/%m/%Y", "%d-%m-%Y", "%d/%m/%y", "%Y-%m-%d"):
            try:
                return datetime.strptime(raw, fmt)
            except ValueError:
                continue
        # "25 December 2026" style handled above; "10:35 PM IST, 25 December 2026"
        m2 = re.search(r"(\d{1,2})\s+(\w+)\s+(\d{4})", raw)
        if m2:
            mon = MONTHS.get(m2.group(2)[:3].lower())
            if mon:
                return datetime(int(m2.group(3)), mon, int(m2.group(1)))
    return fallback


def _direction(text: str, subject: str) -> str | None:
    t = f"{subject}\n{text}"
    credit = re.search(r"\b(received|credited|refund(?:ed)?|reversal|money\s+(?:added|received))\b", t, re.I)
    debit = re.search(r"\b(debited|paid|spent|withdrawn|sent|purchase(?:d)?|payment\s+(?:of|successful|done|failed|declined)|auto-?debit|failed|declined)\b", t, re.I)
    # "You have successfully paid ₹57 to X" / "received ₹22 from X"
    if re.search(r"successfully\s+paid|payment\s+of\s+₹|debited", t, re.I):
        return "debit"
    if re.search(r"successfully\s+received|you\s+received|credited", t, re.I):
        return "credit"
    if debit and not credit:
        return "debit"
    if credit and not debit:
        return "credit"
    return "debit" if debit else ("credit" if credit else None)


def _counterparty(text: str) -> str | None:
    patterns = [
        r"(?:from|to|paid\s+to|received\s+from|sent\s+to|sent\s+by)\s+([A-Z][A-Za-z .&'-]{2,60}?)(?:\s*(?:\n|\||Transaction|Date|UTR|Rs|₹|\.|$))",
        r"(?:from|to)\s+([A-Z][A-Za-z .&'-]{2,60})",
    ]
    for p in patterns:
        m = re.search(p, text)
        if m:
            name = m.group(1).strip(" .|")
            if name and len(name) > 2:
                return name
    return None


def extract_template(subject: str, body_text: str, fallback_date: datetime | None = None) -> Extraction | None:
    """Deterministic extraction for common Indian payment-alert formats."""
    text = f"{subject}\n{body_text}"
    amount_m = AMOUNT_RE.search(text)
    if not amount_m:
        return None
    amount = _parse_amount(amount_m.group(1))
    if not amount or amount <= 0:
        return None

    direction = _direction(text, subject)
    if not direction:
        return None

    txn_at = _parse_date(text, fallback_date)
    tx_ref_m = UTR_RE.search(text) or TXID_RE.search(text)
    bal_m = BALANCE_RE.search(text)
    cp = _counterparty(text)

    if STATUS_RE.search(text):
        status = "failed"
    elif PENDING_RE.search(text) and not re.search(r"\b(successful|completed|done)\b", text, re.I):
        status = "pending"
    else:
        status = "success"

    return Extraction(
        is_transaction=True,
        amount=amount,
        direction=direction,
        counterparty=cp,
        txn_at=txn_at,
        tx_ref=tx_ref_m.group(1) if tx_ref_m else None,
        balance_after=_parse_amount(bal_m.group(1)) if bal_m else None,
        status=status,
        method="template",
    )


async def extract_transaction(subject: str, body_text: str, sender: str,
                              fallback_date: datetime | None = None) -> Extraction:
    """Try templates; fall back to LLM for uncertain candidates."""
    tpl = extract_template(subject, body_text, fallback_date)
    if tpl:
        return tpl

    result = await extract_with_llm(f"From: {sender}\nSubject: {subject}\n\n{body_text[:5000]}")
    if not result or not result.get("is_transaction"):
        return Extraction(is_transaction=False, method="none")

    amount = result.get("amount")
    try:
        amount = float(str(amount).replace(",", "")) if amount is not None else None
    except (ValueError, TypeError):
        amount = None
    if not amount or amount <= 0:
        return Extraction(is_transaction=False, method="none")

    txn_at = None
    if result.get("txn_at"):
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d"):
            try:
                txn_at = datetime.strptime(str(result["txn_at"])[:16], fmt)
                break
            except ValueError:
                continue
    txn_at = txn_at or fallback_date

    bal = result.get("balance_after")
    try:
        bal = float(str(bal).replace(",", "")) if bal is not None else None
    except (ValueError, TypeError):
        bal = None

    direction = result.get("direction") if result.get("direction") in ("debit", "credit") else None
    if not direction:
        return Extraction(is_transaction=False, method="none")

    return Extraction(
        is_transaction=True,
        amount=amount,
        direction=direction,
        merchant=result.get("merchant") or result.get("counterparty"),
        counterparty=result.get("counterparty") or result.get("merchant"),
        txn_at=txn_at,
        tx_ref=result.get("tx_ref"),
        payment_app=result.get("payment_app"),
        balance_after=bal,
        status=result.get("status") or "success",
        category=result.get("category") or "Other",
        method="llm",
        raw=result,
    )
