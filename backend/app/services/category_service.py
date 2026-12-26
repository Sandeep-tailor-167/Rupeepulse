"""Deterministic category suggestion + transaction validation/dedupe."""
import re
from dataclasses import dataclass

CATEGORIES = [
    "Food", "Travel", "Shopping", "Bills", "Subscriptions", "Education",
    "Healthcare", "Entertainment", "Rent", "Transfers", "Income", "Other",
]

_CATEGORY_RULES: list[tuple[str, re.Pattern]] = [
    ("Rent", re.compile(r"\b(rent|lease|pg|hostel|accommodation)\b", re.I)),
    ("Subscriptions", re.compile(r"\b(ott|netflix|spotify|prime|hotstar|zee5|jiocinema|youtube\s*premium|subscription|membership|icloud|google\s*one)\b", re.I)),
    ("Bills", re.compile(r"\b(electricity|water\s*bill|gas\s*bill|broadband|fiber|jiofiber|airtel|vi\s*postpaid|recharge|mobile\s*bill|dth|landline|municipal)\b", re.I)),
    ("Travel", re.compile(r"\b(uber|ola|rapido|metro|bus|train|irctc|flight|petrol|fuel|diesel|toll|parking|redbus|makemytrip|goibibo)\b", re.I)),
    ("Food", re.compile(r"\b(zomato|swiggy|food|restaurant|cafe|bakery|pizza|burger|domino|kfc|mcdonald|starbucks|meal|lunch|dinner|grocer|blinkit|zepto|instamart|bigbasket|dmart)\b", re.I)),
    ("Healthcare", re.compile(r"\b(pharmacy|hospital|clinic|medical|medicine|medPlus|diagnostic|pathlab|health)\b", re.I)),
    ("Education", re.compile(r"\b(course|udemy|coursera|upgrad|byju|class\s*12|tuition|fees|exam|book)\b", re.I)),
    ("Entertainment", re.compile(r"\b(movie|pvr|inox|bookmyshow|gaming|steam|playstation|concert|event)\b", re.I)),
    ("Shopping", re.compile(r"\b(amazon|flipkart|myntra|ajio|nykaa|shopping|store|mall|fashion|clothes|electronics|croma|reliance\s*digital)\b", re.I)),
    ("Transfers", re.compile(r"\b(transfer|sent\s*to|received\s*from|family|friend|self\s*transfer|own\s*account)\b", re.I)),
    ("Income", re.compile(r"\b(salary|stipend|freelance|invoice|payment\s*received|income|payout)\b", re.I)),
]


def suggest_category(text: str, direction: str) -> str:
    for name, pat in _CATEGORY_RULES:
        if pat.search(text):
            return name
    return "Income" if direction == "credit" else "Other"


@dataclass
class ValidationResult:
    ok: bool
    reason: str = ""


def validate_candidate(amount: float | None, txn_at=None, direction: str | None = None) -> ValidationResult:
    """Reject incomplete transactions — nothing incomplete is stored."""
    if amount is None or amount <= 0:
        return ValidationResult(False, "missing_or_invalid_amount")
    if txn_at is None:
        return ValidationResult(False, "missing_date")
    if direction not in ("debit", "credit"):
        return ValidationResult(False, "missing_direction")
    return ValidationResult(True)
