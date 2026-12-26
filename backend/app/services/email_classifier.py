"""Layer-2 classifier: fast deterministic checks before any LLM call."""
import re
from dataclasses import dataclass

CURRENCY_RE = re.compile(r"(?:Rs\.?|INR|₹)\s*([\d,]+(?:\.\d{1,2})?)", re.I)

ACTION_KEYWORDS = re.compile(
    r"\b(debited|credited|withdrawn|spent|paid|payment\s+(?:of|received|successful|done|failed|declined)|"
    r"transferred|received|auto-?debit|mandate|sent|refund(?:ed)?|reversal|"
    r"failed|declined|unsuccessful)\b",
    re.I,
)

NEGATIVE_KEYWORDS = re.compile(
    r"(otp\s+is|one\s+time\s+password|credit\s+card\s+statement|minimum\s+amount\s+due|"
    r"pre-?approved\s+loan|flat\s+\d+%\s+off|offer\s+ends|cashback\s+offer|"
    r"login\s+otp|verify\s+your|password\s+reset|account\s+statement\s+is\s+ready)",
    re.I,
)

KNOWN_DOMAINS = {
    # banks
    "hdfcbank.net", "icicibank.com", "sbi.co.in", "axisbank.com", "kotak.com",
    "yesbank.in", "indusind.com", "bobibank.com", "pnbindia.in", "federalbank.co.in",
    "idfcfirstbank.com", "bandhanbank.com", "rblbank.com", "sc.com", "citi.com",
    # wallets / UPI / gateways
    "paytm.com", "phonepe.com", "razorpay.com", "amazonpay.in", "google.com",
    "famapp.in", "cred.club", "mobikwik.com", "bhimupi.org.in", "npcibank.in",
    "pineaxis.com", "freecharge.in", "jiomoney.com", "whatsapp.com",
}

GENERIC_SENDER_DOMAINS = {"gmail.com", "yahoo.com", "outlook.com", "hotmail.com", "rediffmail.com"}


@dataclass
class Classification:
    is_candidate: bool
    reason: str
    has_amount: bool
    has_action: bool
    sender_domain: str


def classify(sender: str, subject: str, body_text: str) -> Classification:
    text = f"{subject}\n{body_text}"
    domain = ""
    if "@" in sender:
        domain = sender.rsplit("@", 1)[-1].strip().lower().strip(">").strip()

    amount_m = CURRENCY_RE.search(text)
    has_amount = bool(amount_m)
    has_action = bool(ACTION_KEYWORDS.search(text))

    if NEGATIVE_KEYWORDS.search(text):
        return Classification(False, "negative_keyword", has_amount, has_action, domain)

    domain_known = domain in KNOWN_DOMAINS or any(domain.endswith("." + d) for d in KNOWN_DOMAINS)

    # Strong pass: known sender + amount + action
    if domain_known and has_amount and has_action:
        return Classification(True, "known_domain", has_amount, has_action, domain)

    # Medium pass: amount + action anywhere (catches apps like FamApp alerts via gmail-ish senders)
    if has_amount and has_action:
        return Classification(True, "keywords", has_amount, has_action, domain)

    # Amount + known domain alone (some alerts lack action verbs in body snippet)
    if domain_known and has_amount:
        return Classification(True, "domain_amount", has_amount, has_action, domain)

    return Classification(False, "no_signals", has_amount, has_action, domain)
