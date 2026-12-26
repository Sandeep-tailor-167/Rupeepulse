"""Stage 1+2 of the email pipeline: candidate discovery heuristics and a
deterministic financial-transaction classifier.

Only emails that look like bank/wallet/payment alerts are passed to the
extractor stage. Original bodies are never persisted — classification uses
metadata + (when needed) in-memory body text.
"""
import re
from dataclasses import dataclass, field

# Layer 1: Targeted Gmail API query for Indian financial emails
# Don't fetch every email — only those likely to be bank/UPI/card transactions
DISCOVERY_QUERIES = [
    # Combined query for Indian banking and UPI transactions
    "(debited OR credited OR \"spent on\" OR \"paid to\" OR \"received from\" "
    "OR \"UPI\" OR \"Payment\" OR \"IMPS\" OR \"NEFT\" OR \"RTGS\" OR \"transaction alert\") "
    "(\"Rs.\" OR \"INR\" OR \"₹\") "
    "-unsubscribe -newsletter -offer -cashback -\"login OTP\") newer_than:365d",
]

# Layer 2: Known Indian banks, payment gateways, and card issuers
BANK_SENDER_DOMAINS = {
    # Major Indian banks
    "hdfcbank.net", "icicibank.com", "sbi.co.in", "axisbank.com",
    "kotak.com", "yesbank.in", "idfcfirstbank.com", "indusind.com",
    "pnb.co.in", "bankofbaroda.co.in", "unionbankofindia.com", "canarabank.com",
    "bankofindia.co.in", "centralbankofindia.co.in", "indianbank.co.in",
    # UPI / Wallets / Gateways
    "paytm.com", "phonepe.com", "google.com",  # payments-noreply@google.com
    "razorpay.com", "cashfree.com", "jupiter.in", "fi.money",
    # Merchant billing (for bills, not transactions)
    "amazon.in", "netflix.com", "spotify.com", "zomato.com", "swiggy.com",
    "airtel.in", "jio.com", "reliance.com", "irctc.co.in", "makemytrip.com",
    "uber.com", "ola.cabs", "flipkart.com", "myntra.com", "bigbasket.com",
}

# Layer 2: Negative keyword blocklist — reject false positives
NEGATIVE_KEYWORDS = [
    "otp is", "one time password", "credit card statement", "minimum amount due",
    "pre-approved loan", "flat 50% off", "failed transaction", "login verification",
    "subscription renewal reminder", "account statement", "e-statement",
]

FINANCIAL_SUBJECT_RE = re.compile(
    r"\b(transaction|txn|payment|paid|received|sent|debited|credited|debit|credit|"
    r"spent|purchase|withdrawal|transfer|upi|imps|neft|rtgs|"
    r"card.*(alert|transaction)|otp.*(payment|transaction)|"
    r"successful.*(payment|transaction)|payment.*successful|"
    r"amount.*(debited|credited)|rs\.?\s*\d|₹\s*[\d,])\b",
    re.IGNORECASE,
)

# Subject looks money-related → worth fetching the body for classification.
MONEY_SUBJECT_RE = re.compile(
    r"(₹\s*[\d,]|rs\.?\s*\d|\b(paid|payment|received|sent|debited|credited|"
    r"spent|withdrawn|transfer|balance|amount)\b)",
    re.IGNORECASE,
)

OTP_ONLY_RE = re.compile(
    r"\b(otp|one.time.password|verification code)\b", re.IGNORECASE)

BILLING_SUBJECT_RE = re.compile(
    r"\b(invoice|subscription|renewal|billing|receipt|statement|"
    r"autopay|mandate)\b", re.IGNORECASE)


@dataclass
class EmailCandidate:
    message_id: str
    gmail_account_id: int
    gmail_thread_id: str | None
    sender: str
    subject: str
    received_at: str | None       # RFC 2822 Date header
    query: str                    # which discovery query matched
    body: str = field(default="", repr=False)  # in-memory only, never persisted


def sender_domain(sender: str) -> str:
    m = re.search(r"@([A-Za-z0-9.-]+)", sender or "")
    return m.group(1).lower() if m else ""


def is_bank_sender(sender: str) -> bool:
    domain = sender_domain(sender)
    return any(domain == d or domain.endswith("." + d) for d in BANK_SENDER_DOMAINS)


def classify_email(candidate: EmailCandidate) -> str:
    """Return 'transaction' | 'bill' | 'noise'.

    Layer 2 fast rule-based classifier:
    1. Sender domain check (high confidence for banks/wallets)
    2. Required pattern match (Currency + Action verb)
    3. Negative keyword blocklist (reject false positives)

    transaction: bank/wallet/payment alert likely containing txn details
    bill:        subscription/invoice/renewal notice
    noise:       everything else (newsletters, OTP-only, promos)
    """
    subject = candidate.subject or ""
    body = candidate.body or ""
    text = f"{subject}\n{body[:2000]}"

    # Layer 2.3: Negative keyword blocklist — reject false positives immediately
    text_lower = text.lower()
    for neg in NEGATIVE_KEYWORDS:
        if neg in text_lower:
            return "noise"

    # OTP-only messages carry no transaction data.
    if OTP_ONLY_RE.search(text) and not re.search(r"\b(rs\.?|₹|amount|txn|transaction)\b", text, re.IGNORECASE):
        return "noise"

    # Layer 2.1: Sender domain check (high confidence)
    is_bank = is_bank_sender(candidate.sender)

    # Layer 2.2: Required pattern match — Currency + Action verb
    # Currency: Rs., INR, or ₹
    currency_re = re.compile(r"(?:rs\.?|INR|₹)\s*[\d,]+(?:\.\d{1,2})?", re.IGNORECASE)
    has_currency = currency_re.search(text)

    # Action keywords: debited, credited, withdrawn, spent, paid, transferred, received, auto-debit, mandate
    action_re = re.compile(
        r"\b(debited|credited|withdrawn|spent|paid|transferred|received|auto-debit|mandate)\b",
        re.IGNORECASE
    )
    has_action = action_re.search(text)

    # Strong transaction signals from known bank/wallet senders
    if is_bank and has_currency and has_action:
        return "transaction"

    # Even without known sender, if we have both currency and action verbs
    if has_currency and has_action:
        return "transaction"

    # Billing/subscription emails
    if BILLING_SUBJECT_RE.search(subject) and not is_bank:
        return "bill"
    if BILLING_SUBJECT_RE.search(subject) and re.search(
            r"(subscription|renewal|autopay|mandate|billing)", text, re.IGNORECASE):
        return "bill"

    return "noise"


def parse_headers(message: dict) -> dict[str, str]:
    """Extract From/To/Subject/Date from a Gmail metadata-format message."""
    headers = {}
    for h in message.get("payload", {}).get("headers", []):
        name = h.get("name", "").lower()
        if name in ("from", "to", "subject", "date") and name not in headers:
            headers[name] = h.get("value", "")
    return headers


def build_candidate(message: dict, account_id: int, query: str, body: str = "") -> EmailCandidate:
    headers = parse_headers(message)
    return EmailCandidate(
        message_id=message.get("id", ""),
        gmail_account_id=account_id,
        gmail_thread_id=message.get("threadId"),
        sender=headers.get("from", ""),
        subject=headers.get("subject", ""),
        received_at=headers.get("date"),
        query=query,
        body=body,
    )
