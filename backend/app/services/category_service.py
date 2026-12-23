"""Category system: canonical categories + deterministic merchant rules."""
import re

SYSTEM_CATEGORIES = [
    "Food", "Travel", "Shopping", "Bills", "Subscriptions", "Education",
    "Healthcare", "Entertainment", "Rent", "Transfers", "Income", "Other",
]

# Ordered (pattern, category) rules — first match wins. Deterministic only;
# Granite handles ambiguous cases in a later phase.
_MERCHANT_RULES: list[tuple[re.Pattern, str]] = [
    (re.compile(r"swiggy|zomato|instamart|blinkit|bigbasket|zepto|domino|pizza|kfc|mcdonald|starbucks|chai|coffee|bakery|restaurant|dhaba|food", re.I), "Food"),
    (re.compile(r"uber|ola|rapido|metro|bus|irctc|flight|indigo|airline|petrol|fuel|chargezone|ev\s*charge", re.I), "Travel"),
    (re.compile(r"amazon|flipkart|myntra|ajio|nykaa|mall|shopping|store|shop\b|snapdeal|meesho", re.I), "Shopping"),
    (re.compile(r"electricity|water|gas|broadband|jiofiber|airtel|vi\b|bsnl|recharge|bill\b|utility|postpaid|prepaid", re.I), "Bills"),
    (re.compile(r"netflix|spotify|prime\s*video|youtube\s*premium|hotstar|zee5|sonyliv|apple\s*music|gaana|subscription|ott", re.I), "Subscriptions"),
    (re.compile(r"course|udemy|coursera|book|kindle|school|college|tuition|exam", re.I), "Education"),
    (re.compile(r"pharmacy|hospital|clinic|medical|medicine|diagnostic|health|dental|gym", re.I), "Healthcare"),
    (re.compile(r"movie|pvr|inox|gaming|steam|playstation|xbox|concert|event|bookmyshow", re.I), "Entertainment"),
    (re.compile(r"rent|landlord|housing|pg\b|hostel", re.I), "Rent"),
    (re.compile(r"salary|stipend|payroll|payroll|credit\s*advice", re.I), "Income"),
    (re.compile(r"transfer|neft|imps|rtgs|upi\s*transfer|sent\s*to|received\s*from", re.I), "Transfers"),
]

_VALID = set(SYSTEM_CATEGORIES)


def classify(merchant: str | None, description: str | None = None) -> tuple[str, str]:
    """Return (category, source). Deterministic rules only."""
    text = " ".join(filter(None, [merchant, description]))
    if not text.strip():
        return "Other", "default"
    for pattern, category in _MERCHANT_RULES:
        if pattern.search(text):
            return category, "rules"
    return "Other", "default"


def is_valid_category(name: str) -> bool:
    return name in _VALID
