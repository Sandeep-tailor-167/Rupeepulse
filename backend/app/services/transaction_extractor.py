"""Stage 3: deterministic extraction of transaction fields from financial
email bodies. Handles common Indian bank/wallet alert formats (HDFC, ICICI,
SBI, Axis, Paytm, PhonePe, Google Pay). Returns None when nothing usable
is found — the caller then falls back to the Granite agent.

Regex-based on purpose: fast, free, auditable, and covers the bulk of
real alerts. Bodies are processed in memory only.
"""
import re
from dataclasses import dataclass
from datetime import datetime

AMOUNT_RE = re.compile(
    r"(?:rs\.?|inr|₹)\s*(\d[\d,]*(?:\.\d{1,2})?)|"
    r"(\d[\d,]*(?:\.\d{1,2})?)\s*(?:rs\.?|inr|₹)",
    re.IGNORECASE)

DATE_RES = [
    # 12 Jan 2025 / 12-Jan-25 / 12/01/2025 / 01-12-2025
    re.compile(r"\b(\d{1,2})[\s\-/]([A-Za-z]{3})[\s\-/](\d{2,4})\b"),
    re.compile(r"\b(\d{1,2})[\s\-/](\d{1,2})[\s\-/](\d{2,4})\b"),
    re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b"),
]
MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}

# Direction cues: debited/withdrawn/spent/paid → expense; credited/received → income.
DEBIT_RE = re.compile(r"\b(debited|withdrawn|spent|paid|purchase|payment\s+of|sent|transfer\s+to)\b", re.IGNORECASE)
CREDIT_RE = re.compile(r"\b(credited|received|refund|cashback|refund\s+of|deposit)\b", re.IGNORECASE)

# UPI / txn reference
UPI_RE = re.compile(r"\b(upi|vpa|txn\s*(id|ref)|ref|utr|reference)\b[:\s#-]*([A-Za-z0-9@._/-]{4,})", re.IGNORECASE)

# Merchant name heuristics: "at <merchant>", "to <merchant>", merchant field
MERCHANT_RES = [
    re.compile(r"\b(?:at|to|merchant(?:\s+name)?)\s*[:\-]?\s*([A-Za-z0-9 &.'-]{3,60})", re.IGNORECASE),
    re.compile(r"\bpaid\s+to\s+([A-Za-z0-9 &.'-]{3,60})", re.IGNORECASE),
    # Wallet style: "spent ₹500 at Zomato", "paid Rs.200 to Swiggy"
    re.compile(r"\b(?:spent|paid)\s+(?:rs\.?|inr|₹)?\s*[\d,]+(?:\.\d{1,2})?\s+(?:at|on|to)\s+([A-Za-z0-9 &.'-]{3,60})", re.IGNORECASE),
    # UPI style: "to Swiggy using UPI", "sent to Zepto via GPay"
    re.compile(r"\b(?:to|sent to)\s+([A-Za-z0-9 &.'-]{3,60})\s+(?:using|via|through|on)\s+(?:upi|gpay|phonepe|paytm|bhim)", re.IGNORECASE),
]

# Sender → institution guess
INSTITUTION_BY_DOMAIN = {
    "hdfcbank": "HDFC Bank", "hdfc": "HDFC Bank",
    "icici": "ICICI Bank", "sbi.co.in": "SBI", "statebank": "SBI",
    "axisbank": "Axis Bank", "kotak": "Kotak Mahindra",
    "yesbank": "Yes Bank", "idfcfirst": "IDFC First",
    "paytm": "Paytm", "phonepe": "PhonePe",
    "google": "Google Pay", "razorpay": "Razorpay",
}

# Sender/subject → app guess
APP_BY_SENDER = {
    "paytm": "Paytm", "phonepe": "PhonePe", "google": "Google Pay",
    "gpay": "Google Pay", "bhim": "BHIM",
}

KNOWN_MERCHANTS = {
    "netflix": ("Entertainment", "Netflix"), "spotify": ("Entertainment", "Spotify"),
    "amazon": ("Shopping", "Amazon"), "flipkart": ("Shopping", "Flipkart"),
    "zomato": ("Food & Dining", "Zomato"), "swiggy": ("Food & Dining", "Swiggy"),
    "uber": ("Transport", "Uber"), "ola": ("Transport", "Ola"),
    "airtel": ("Utilities", "Airtel"), "jio": ("Utilities", "Jio"),
    "reliance": ("Utilities", "Reliance Jio"), "irctc": ("Travel", "IRCTC"),
    "makemytrip": ("Travel", "MakeMyTrip"), "bigbasket": ("Groceries", "BigBasket"),
    "myntra": ("Shopping", "Myntra"), "hotstar": ("Entertainment", "Hotstar"),
    "prime": ("Entertainment", "Amazon Prime"),
}

CATEGORY_KEYWORDS = {
    "Food & Dining": ["restaurant", "cafe", "food", "zomato", "swiggy", "domino", "mcdonald", "kfc", "pizza"],
    "Groceries": ["grocery", "mart", "supermarket", "bigbasket", "blinkit", "zepto", "instamart", "dmart", "reliance fresh"],
    "Transport": ["uber", "ola", "rapido", "petrol", "fuel", "cng", "parking", "metro", "bus", "train"],
    "Shopping": ["amazon", "flipkart", "myntra", "ajio", "shop", "store", "mall"],
    "Entertainment": ["netflix", "spotify", "hotstar", "prime video", "bookmyshow", "pvr", "inox", "movie", "gaming"],
    "Utilities": ["electricity", "water", "gas", "airtel", "jio", "vi ", "bsnl", "broadband", "dth", "postpaid"],
    "Healthcare": ["hospital", "clinic", "pharmacy", "medical", "health", "apollo", "medplus"],
    "Travel": ["flight", "hotel", "irctc", "makemytrip", "goibibo", "booking.com", "airbnb", "visa"],
    "Education": ["course", "udemy", "coursera", "school", "college", "tuition", "exam"],
    "Rent": ["rent", "lease", "maintenance"],
}


@dataclass
class ExtractedTransaction:
    amount: float
    direction: str            # "debit" | "credit"
    occurred_at: datetime | None
    merchant: str | None
    upi_ref: str | None
    account_hint: str | None  # masked account/card from email, if present
    institution: str | None
    app: str | None
    category: str | None


def _first_amount(text: str) -> float | None:
    for m in AMOUNT_RE.finditer(text):
        raw = m.group(1) or m.group(2)
        try:
            return float(raw.replace(",", ""))
        except ValueError:
            continue
    return None


def _parse_date(text: str) -> datetime | None:
    for rx in DATE_RES:
        m = rx.search(text)
        if not m:
            continue
        try:
            if rx is DATE_RES[0]:
                d, mon, y = int(m.group(1)), MONTHS.get(m.group(2)[:3].lower()), int(m.group(3))
                if y < 100:
                    y += 2000
                if mon:
                    return datetime(y, mon, d)
            elif rx is DATE_RES[1]:
                a, b, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
                if y < 100:
                    y += 2000
                # Heuristic: first >12 → DD/MM, else try MM/DD then DD/MM
                if a > 12:
                    return datetime(y, b, a)
                if b > 12:
                    return datetime(y, a, b)
                return datetime(y, a, b)  # default MM/DD
            else:
                return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            continue
    return None


def _direction(text: str) -> str:
    debit = bool(DEBIT_RE.search(text))
    credit = bool(CREDIT_RE.search(text))
    if debit and not credit:
        return "debit"
    if credit and not debit:
        return "credit"
    # Tie / neither: sender-side heuristics already applied upstream;
    # bank alerts usually say "debited" explicitly.
    return "debit" if debit else ("credit" if credit else "debit")


def _merchant(text: str) -> str | None:
    for rx in MERCHANT_RES:
        m = rx.search(text)
        if m:
            name = m.group(1).strip(" .,-")
            # Trim at newline/keywords
            name = re.split(r"[\n\r]|\b(?:on|at|ref|txn|account|card)\b", name, flags=re.IGNORECASE)[0].strip()
            if 2 < len(name) < 60 and not re.fullmatch(r"[\d\s.,-]+", name):
                return name.title() if name.islower() else name
    return None


def _masked_account(text: str) -> str | None:
    m = re.search(r"(?:a/c|account|acct)[^\n]{0,20}?(?:xx|xx\*+|\*{2,}|ending)\s*([\dXx*]{2,})", text, re.IGNORECASE)
    if m:
        return m.group(1)
    m = re.search(r"\b(x{2,}\d{4}|\*{4,}\d{4}|\d{4}\s*x{2,})\b", text, re.IGNORECASE)
    return m.group(1) if m else None


def _institution(sender: str) -> str | None:
    s = sender.lower()
    for key, name in INSTITUTION_BY_DOMAIN.items():
        if key in s:
            return name
    return None


def _app(sender: str) -> str | None:
    s = sender.lower()
    for key, name in APP_BY_SENDER.items():
        if key in s:
            return name
    return None


def guess_category(merchant: str | None, text: str = "") -> str | None:
    hay = f"{merchant or ''} {text[:500]}".lower()
    for cat, words in CATEGORY_KEYWORDS.items():
        if any(w in hay for w in words):
            return cat
    # Known merchant map
    if merchant:
        ml = merchant.lower()
        for key, (cat, _) in KNOWN_MERCHANTS.items():
            if key in ml:
                return cat
    return None


def extract_transaction(body: str, sender: str = "") -> ExtractedTransaction | None:
    """Try to extract a transaction from an email body. Returns None if no
    amount + direction signal is found."""
    if not body:
        return None
    # Focus on first ~4000 chars — alerts put details at top.
    text = body[:4000]
    amount = _first_amount(text)
    if amount is None or amount <= 0:
        return None
    direction = _direction(text)
    merchant = _merchant(text)
    m = UPI_RE.search(text)
    upi_ref = m.group(m.lastindex) if m else None
    inst = _institution(sender)
    app = _app(sender)
    return ExtractedTransaction(
        amount=amount,
        direction=direction,
        occurred_at=_parse_date(text),
        merchant=merchant,
        upi_ref=upi_ref,
        account_hint=_masked_account(text),
        institution=inst,
        app=app,
        category=guess_category(merchant, text),
    )
