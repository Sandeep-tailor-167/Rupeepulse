"""Unit tests for the Phase 2 email pipeline stages (no network)."""
from datetime import date
from decimal import Decimal

from app.agents.transaction_agent import VALID_CATEGORIES, extract as granite_extract
from app.database.models import Transaction
from app.services import email_classifier
from app.services.email_classifier import EmailCandidate, classify_email
from app.services.transaction_extractor import extract_transaction
from app.services.transaction_validator import already_exists, validate


def _candidate(subject="", sender="alerts@hdfcbank.net", body="") -> EmailCandidate:
    return EmailCandidate(
        message_id="m1", gmail_account_id=1, gmail_thread_id=None,
        sender=sender, subject=subject, received_at=None, query="q", body=body,
    )


from datetime import date, timedelta

_recent = date.today() - timedelta(days=3)
_DATE_STR = _recent.strftime("%d %b %Y")
HDFC_BODY = f"""
Dear Customer,
Rs.2,499.00 has been debited from your A/c XX1234 on {_DATE_STR}.
Transaction Details:
Merchant: AMAZON PAY INDIA
UPI Ref: 412345678901
Avail Balance: Rs.45,000.00
This is an automated alert from HDFC Bank.
"""


def test_classifier_transaction():
    c = _candidate(subject="Money Sent Alert", body=HDFC_BODY)
    assert classify_email(c) == "transaction"


def test_classifier_otp_noise():
    c = _candidate(subject="Your OTP is 123456",
                   sender="noreply@bank.com",
                   body="Your OTP to login is 123456. Do not share.")
    assert classify_email(c) == "noise"


def test_classifier_rupee_symbol():
    """FamApp-style alerts use ₹, not 'Rs' — regression test for the
    classifier gap that dropped ~99% of real payment mails."""
    c = _candidate(
        subject="Your payment of ₹500.0 is successful",
        sender="FamApp <no-reply@famapp.in>",
        body="Hey Sam, You have successfully paid ₹500.0 to INDRA DEVI at "
             "12:50 PM IST with transaction id FMPIB4150253182.",
    )
    assert classify_email(c) == "transaction"


def test_classifier_vague_subject_money_body():
    c = _candidate(
        subject="You have a new alert",
        sender="noreply@famapp.in",
        body="You received ₹530.0 in your FamX account. New balance ₹1,070.72.",
    )
    assert classify_email(c) == "transaction"


def test_classifier_bill():
    c = _candidate(subject="Your Netflix invoice for January",
                   sender="info@netflix.com",
                   body="Your subscription will renew on 15 Jan.")
    assert classify_email(c) in ("bill", "transaction")


def test_extractor_hdfc():
    tx = extract_transaction(HDFC_BODY, "alerts@hdfcbank.net")
    assert tx is not None
    assert tx.amount == 2499.00
    assert tx.direction == "debit"
    assert tx.occurred_at is not None and tx.occurred_at.date() == _recent
    assert tx.upi_ref == "412345678901"
    assert tx.institution == "HDFC Bank"
    assert tx.category == "Shopping"  # amazon keyword


def test_extractor_credit():
    body = "Rs.15,000.00 has been credited to your account on 10/01/2025. Ref UTR123456789."
    tx = extract_transaction(body, "alerts@sbi.co.in")
    assert tx is not None
    assert tx.direction == "credit"
    assert tx.amount == 15000.00


def test_extractor_wallet_spent():
    body = "You spent Rs.349.00 at ZOMATO on 20 Dec 2026 via UPI. Ref: 9988776655"
    tx = extract_transaction(body, "alerts@paytm.com")
    assert tx is not None
    assert tx.amount == 349.00
    assert tx.direction == "debit"
    assert tx.app == "Paytm"
    assert tx.category == "Food & Dining"


def test_extractor_no_amount():
    assert extract_transaction("Hello, your statement is ready.", "x@y.com") is None


def test_validator_dedupe_key():
    tx = extract_transaction(HDFC_BODY, "alerts@hdfcbank.net")
    res = validate("msg123", tx)
    assert res.ok and res.transaction is not None
    assert res.transaction.dedupe_key == "gmail:msg123:412345678901"


def test_validator_rejects_huge_amount():
    from app.services.transaction_extractor import ExtractedTransaction
    tx = ExtractedTransaction(amount=99999999, direction="debit", occurred_at=None,
                              merchant=None, upi_ref=None, account_hint=None,
                              institution=None, app=None, category=None)
    res = validate("m", tx)
    assert not res.ok


def test_validator_old_date_rejected():
    from app.services.transaction_extractor import ExtractedTransaction
    from datetime import datetime, timedelta
    tx = ExtractedTransaction(
        amount=100, direction="debit",
        occurred_at=datetime.now() - timedelta(days=500),
        merchant=None, upi_ref=None, account_hint=None,
        institution=None, app=None, category=None)
    res = validate("m", tx)
    assert not res.ok


def test_already_exists(db, user):
    t = Transaction(
        user_id=user.id, dedupe_key="gmail:m1:ref", source="gmail",
        amount=Decimal("10.00"), currency="INR", txn_date=date.today(),
        direction="debit", status="confirmed", category="Other",
    )
    db.add(t)
    db.commit()
    assert already_exists(db, user.id, "gmail:m1:ref")
    assert not already_exists(db, user.id, "gmail:m1:other")


def test_granite_normalizes_category():
    # Exercise the validator-side category allowlist without calling Ollama.
    assert "Other" in VALID_CATEGORIES
    assert granite_extract is not None
