from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.connection import get_db
from app.database.models import (
    FinancialAccount,
    IncomeSource,
    PaymentApp,
    PlannedExpense,
    RecurringPayment,
    Transaction,
    User,
)
from app.schemas.finance import (
    AccountIn,
    AccountPatch,
    BillIn,
    BillPatch,
    IncomeIn,
    PaymentAppIn,
    PlannedExpenseIn,
    PlannedPatch,
)
from app.services.recurring_service import detect_recurring

router = APIRouter(prefix="/api", tags=["finance"])


def _get_or_404(model, obj_id: int, user_id: int, db: Session):
    obj = db.scalar(select(model).where(model.id == obj_id, model.user_id == user_id))
    if not obj:
        raise HTTPException(404, "Not found")
    return obj


# ---------------- Financial accounts + payment apps ----------------

@router.get("/accounts")
def list_accounts(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    accounts = db.scalars(select(FinancialAccount).where(FinancialAccount.user_id == user.id)).all()
    apps = db.scalars(select(PaymentApp).where(PaymentApp.user_id == user.id)).all()
    return {
        "accounts": [
            {"id": a.id, "name": a.name, "kind": a.kind, "balance": float(a.balance) if a.balance is not None else None,
             "currency": a.currency, "is_active": a.is_active}
            for a in accounts
        ],
        "payment_apps": [
            {"id": p.id, "name": p.name, "linked_account_id": p.linked_account_id,
             "balance": float(p.balance) if p.balance is not None else None,
             "is_standalone": p.is_standalone, "is_active": p.is_active}
            for p in apps
        ],
        # known funds = bank/wallet balances + standalone app balances (no double count)
        "total_known_funds": round(sum(
            float(a.balance or 0) for a in accounts if a.is_active
        ) + sum(
            float(p.balance or 0) for p in apps if p.is_active and p.is_standalone
        ), 2),
    }


@router.post("/accounts", status_code=201)
def add_account(body: AccountIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    acc = FinancialAccount(user_id=user.id, name=body.name, kind=body.kind, balance=body.balance)
    db.add(acc)
    db.commit()
    db.refresh(acc)
    return {"id": acc.id, "name": acc.name, "kind": acc.kind, "balance": float(acc.balance) if acc.balance is not None else None}


@router.patch("/accounts/{account_id}")
def patch_account(account_id: int, body: AccountPatch, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    acc = _get_or_404(FinancialAccount, account_id, user.id, db)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(acc, k, v)
    db.commit()
    return {"ok": True}


@router.delete("/accounts/{account_id}", status_code=204)
def delete_account(account_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    acc = _get_or_404(FinancialAccount, account_id, user.id, db)
    db.delete(acc)
    db.commit()


@router.post("/payment-apps", status_code=201)
def add_payment_app(body: PaymentAppIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if body.linked_account_id:
        _get_or_404(FinancialAccount, body.linked_account_id, user.id, db)
    app = PaymentApp(user_id=user.id, name=body.name, linked_account_id=body.linked_account_id,
                     balance=body.balance, is_standalone=body.is_standalone)
    db.add(app)
    db.commit()
    db.refresh(app)
    return {"id": app.id}


@router.patch("/payment-apps/{app_id}")
def patch_payment_app(app_id: int, body: AccountPatch, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    app = _get_or_404(PaymentApp, app_id, user.id, db)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(app, k, v)
    db.commit()
    return {"ok": True}


@router.delete("/payment-apps/{app_id}", status_code=204)
def delete_payment_app(app_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    app = _get_or_404(PaymentApp, app_id, user.id, db)
    db.delete(app)
    db.commit()


# ---------------- Income ----------------

@router.get("/income")
def list_income(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(IncomeSource).where(IncomeSource.user_id == user.id)).all()
    return [
        {"id": i.id, "name": i.name, "amount": float(i.amount), "frequency": i.frequency,
         "is_confirmed": i.is_confirmed, "created_at": i.created_at.isoformat() if i.created_at else None}
        for i in rows
    ]


@router.post("/income", status_code=201)
def add_income(body: IncomeIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    inc = IncomeSource(user_id=user.id, name=body.name, amount=body.amount,
                       frequency=body.frequency, is_confirmed=body.is_confirmed)
    db.add(inc)
    db.commit()
    db.refresh(inc)
    return {"id": inc.id}


@router.patch("/income/{income_id}")
def patch_income(income_id: int, body: IncomeIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    inc = _get_or_404(IncomeSource, income_id, user.id, db)
    inc.name, inc.amount, inc.frequency, inc.is_confirmed = body.name, body.amount, body.frequency, body.is_confirmed
    db.commit()
    return {"ok": True}


@router.delete("/income/{income_id}", status_code=204)
def delete_income(income_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    inc = _get_or_404(IncomeSource, income_id, user.id, db)
    db.delete(inc)
    db.commit()


# ---------------- Bills / recurring payments ----------------

@router.get("/bills")
def list_bills(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(RecurringPayment).where(RecurringPayment.user_id == user.id)
                      .order_by(RecurringPayment.is_confirmed, RecurringPayment.next_due)).all()
    return [
        {"id": b.id, "merchant": b.merchant, "amount": float(b.amount), "frequency": b.frequency,
         "category": b.category, "next_due": b.next_due.isoformat() if b.next_due else None,
         "is_confirmed": b.is_confirmed, "is_active": b.is_active, "occurrences": b.occurrences,
         "candidate": not b.is_confirmed}
        for b in rows
    ]


@router.post("/bills/detect")
def run_detection(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    n = detect_recurring(db, user.id)
    return {"new_candidates": n}


@router.post("/bills", status_code=201)
def add_bill(body: BillIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    bill = RecurringPayment(user_id=user.id, merchant=body.merchant, amount=body.amount,
                            frequency=body.frequency, category=body.category,
                            next_due=body.next_due, is_confirmed=body.is_confirmed)
    db.add(bill)
    db.commit()
    db.refresh(bill)
    return {"id": bill.id}


@router.patch("/bills/{bill_id}")
def patch_bill(bill_id: int, body: BillPatch, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    bill = _get_or_404(RecurringPayment, bill_id, user.id, db)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(bill, k, v)
    db.commit()
    return {"ok": True}


@router.delete("/bills/{bill_id}", status_code=204)
def delete_bill(bill_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    bill = _get_or_404(RecurringPayment, bill_id, user.id, db)
    db.delete(bill)
    db.commit()


# ---------------- Planned (occasional) expenses ----------------

@router.get("/planned-expenses")
def list_planned(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(PlannedExpense).where(PlannedExpense.user_id == user.id)
                      .order_by(PlannedExpense.planned_date)).all()
    return [
        {"id": p.id, "name": p.name, "amount": float(p.amount), "category": p.category,
         "planned_date": p.planned_date.isoformat() if p.planned_date else None,
         "frequency": p.frequency}
        for p in rows
    ]


@router.post("/planned-expenses", status_code=201)
def add_planned(body: PlannedExpenseIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = PlannedExpense(user_id=user.id, name=body.name, amount=body.amount, category=body.category,
                       planned_date=body.planned_date, frequency=body.frequency)
    db.add(p)
    db.commit()
    db.refresh(p)
    return {"id": p.id}


@router.patch("/planned-expenses/{pid}")
def patch_planned(pid: int, body: PlannedPatch, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = _get_or_404(PlannedExpense, pid, user.id, db)
    for k, v in body.model_dump(exclude_unset=True).items():
        setattr(p, k, v)
    db.commit()
    return {"ok": True}


@router.delete("/planned-expenses/{pid}", status_code=204)
def delete_planned(pid: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = _get_or_404(PlannedExpense, pid, user.id, db)
    db.delete(p)
    db.commit()
