"""Transaction service: deterministic listing, filtering, sorting,
deduplication, and the one-time category correction rule."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from app.database.models import (
    CategoryCorrection,
    FinancialAccount,
    PaymentApp,
    RecurringPayment,
    Transaction,
    TransactionDirection,
    TransactionSource,
    TransactionStatus,
)

SORTABLE = {
    "date": Transaction.txn_date,
    "amount": Transaction.amount,
    "category": Transaction.category,
    "merchant": Transaction.merchant,
    "type": Transaction.direction,
    "app": PaymentApp.name,
}


def _apply_filters(
    stmt: Select,
    *,
    user_id: int,
    date_from: date | None = None,
    date_to: date | None = None,
    category: str | None = None,
    direction: str | None = None,
    payment_app_id: int | None = None,
    q: str | None = None,
    include_bills: bool = True,
) -> Select:
    stmt = stmt.where(Transaction.user_id == user_id)
    if date_from:
        stmt = stmt.where(Transaction.txn_date >= date_from)
    if date_to:
        stmt = stmt.where(Transaction.txn_date <= date_to)
    if category:
        stmt = stmt.where(Transaction.category == category)
    if direction in ("debit", "credit"):
        stmt = stmt.where(Transaction.direction == TransactionDirection(direction))
    if payment_app_id:
        stmt = stmt.where(Transaction.payment_app_id == payment_app_id)
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(Transaction.merchant.ilike(like), Transaction.description.ilike(like)))
    if not include_bills:
        stmt = stmt.where(Transaction.recurring_payment_id.is_(None))
    return stmt


def list_transactions(
    db: Session,
    *,
    user_id: int,
    date_from: date | None = None,
    date_to: date | None = None,
    category: str | None = None,
    direction: str | None = None,
    payment_app_id: int | None = None,
    q: str | None = None,
    sort: str = "date",
    order: str = "desc",
    page: int = 1,
    page_size: int = 50,
    include_bills: bool = True,
) -> tuple[list[dict], int]:
    stmt = (
        select(Transaction)
        .outerjoin(PaymentApp, Transaction.payment_app_id == PaymentApp.id)
    )
    stmt = _apply_filters(
        stmt, user_id=user_id, date_from=date_from, date_to=date_to,
        category=category, direction=direction, payment_app_id=payment_app_id,
        q=q, include_bills=include_bills,
    )

    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0

    sort_col = SORTABLE.get(sort, Transaction.txn_date)
    ordering = sort_col.asc() if order == "asc" else sort_col.desc()
    # Stable secondary ordering
    stmt = stmt.order_by(ordering, Transaction.id.desc())

    rows = db.scalars(stmt.offset((page - 1) * page_size).limit(page_size)).all()
    # re-query with relationships for names
    items = []
    for t in rows:
        app = db.get(PaymentApp, t.payment_app_id) if t.payment_app_id else None
        fa = db.get(FinancialAccount, t.financial_account_id) if t.financial_account_id else None
        rp = db.get(RecurringPayment, t.recurring_payment_id) if t.recurring_payment_id else None
        items.append({
            "id": t.id,
            "merchant": t.merchant,
            "description": t.description,
            "amount": t.amount,
            "currency": t.currency,
            "txn_date": t.txn_date,
            "txn_time": t.txn_time,
            "direction": t.direction.value if hasattr(t.direction, "value") else t.direction,
            "status": t.status.value if hasattr(t.status, "value") else t.status,
            "category": t.category,
            "predicted_category": t.predicted_category,
            "classification_source": t.classification_source,
            "correction_used": t.correction_used,
            "payment_method": t.payment_method,
            "transaction_ref": t.transaction_ref,
            "source": t.source.value if hasattr(t.source, "value") else t.source,
            "payment_app_name": app.name if app else None,
            "financial_account_name": fa.name if fa else None,
            "recurring_payment_name": rp.name if rp else None,
            "is_bill": t.recurring_payment_id is not None,
        })
    return items, total


def spending_totals(db: Session, user_id: int, date_from: date, date_to: date) -> dict[str, Decimal]:
    rows = db.execute(
        select(Transaction.category, func.coalesce(func.sum(Transaction.amount), 0))
        .where(
            Transaction.user_id == user_id,
            Transaction.txn_date >= date_from,
            Transaction.txn_date <= date_to,
            Transaction.direction == TransactionDirection.debit,
        )
        .group_by(Transaction.category)
    ).all()
    return {cat: Decimal(str(total)) for cat, total in rows}


def month_bounds(d: date | None = None) -> tuple[date, date]:
    today = d or date.today()
    start = today.replace(day=1)
    if today.month == 12:
        end = today.replace(year=today.year + 1, month=1, day=1) - timedelta(days=1)
    else:
        end = today.replace(month=today.month + 1, day=1) - timedelta(days=1)
    return start, end


def create_manual(
    db: Session, *, user_id: int, merchant: str, amount: Decimal, txn_date: date,
    direction: str = "debit", category: str | None = None,
    payment_app_id: int | None = None, description: str | None = None,
) -> Transaction:
    """Manually entered transaction (source='manual'). Amount stored positive;
    direction carries debit/credit semantics."""
    import uuid
    from app.services.category_service import classify

    cat, src = classify(merchant, description)
    if category:
        cat = category
    t = Transaction(
        user_id=user_id,
        dedupe_key=f"manual:{uuid.uuid4().hex}",
        source=TransactionSource.manual,
        merchant=merchant,
        description=description,
        amount=Decimal(str(amount)),
        currency="INR",
        txn_date=txn_date,
        direction=TransactionDirection(direction),
        status=TransactionStatus.confirmed,
        category=cat,
        predicted_category=cat,
        classification_source="user" if category else src,
        payment_app_id=payment_app_id,
    )
    db.add(t)
    db.commit()
    db.refresh(t)
    return t


class CorrectionError(Exception):
    pass


def correct_category(db: Session, user_id: int, transaction_id: int, new_category: str) -> Transaction:
    """Enforce the product rule: only today's transactions, one correction each,
    correction becomes permanent."""
    t = db.scalar(select(Transaction).where(Transaction.id == transaction_id, Transaction.user_id == user_id))
    if t is None:
        raise CorrectionError("Transaction not found")
    if t.correction_used:
        raise CorrectionError("Category already corrected — corrections are permanent")
    if t.txn_date != date.today():
        raise CorrectionError("Only today's transactions can be corrected")
    if t.category == new_category:
        raise CorrectionError("Category unchanged")

    old = t.category
    t.predicted_category = t.predicted_category or old
    t.category = new_category
    t.correction_used = True
    t.corrected_at = datetime.now(timezone.utc).replace(tzinfo=None)
    t.classification_source = "user"
    db.add(CategoryCorrection(transaction_id=t.id, user_id=user_id, old_category=old, new_category=new_category))
    db.commit()
    db.refresh(t)
    return t
