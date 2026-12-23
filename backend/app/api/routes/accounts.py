"""Financial accounts, payment apps, and balance snapshots."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.connection import get_db
from app.database.models import (
    AccountBalance,
    FinancialAccount,
    FinancialAccountType,
    PaymentApp,
    User,
)
from app.schemas import (
    BalanceIn,
    FinancialAccountIn,
    FinancialAccountOut,
    PaymentAppIn,
    PaymentAppOut,
)

router = APIRouter(tags=["accounts"])


def _fa_out(db: Session, fa: FinancialAccount) -> FinancialAccountOut:
    bal = db.scalars(
        select(AccountBalance)
        .where(AccountBalance.financial_account_id == fa.id)
        .order_by(AccountBalance.as_of.desc(), AccountBalance.id.desc())
        .limit(1)
    ).first()
    return FinancialAccountOut(
        id=fa.id, name=fa.name,
        account_type=fa.account_type.value if hasattr(fa.account_type, "value") else fa.account_type,
        institution=fa.institution, masked_ref=fa.masked_ref,
        latest_balance=bal.balance if bal else None,
        balance_as_of=bal.as_of if bal else None,
        balance_is_confirmed=bal.is_confirmed if bal else None,
    )


# ---------- financial accounts ----------
@router.get("/accounts/financial", response_model=list[FinancialAccountOut])
def list_financial_accounts(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [_fa_out(db, fa) for fa in db.scalars(
        select(FinancialAccount).where(FinancialAccount.user_id == user.id).order_by(FinancialAccount.id)
    ).all()]


@router.post("/accounts/financial", response_model=FinancialAccountOut, status_code=201)
def create_financial_account(
    payload: FinancialAccountIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        atype = FinancialAccountType(payload.account_type)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "account_type must be bank|wallet") from exc
    fa = FinancialAccount(
        user_id=user.id, name=payload.name, account_type=atype,
        institution=payload.institution, masked_ref=payload.masked_ref,
    )
    db.add(fa)
    db.commit()
    db.refresh(fa)
    return _fa_out(db, fa)


@router.delete("/accounts/financial/{account_id}", status_code=204)
def delete_financial_account(account_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    fa = db.scalar(select(FinancialAccount).where(FinancialAccount.id == account_id, FinancialAccount.user_id == user.id))
    if fa is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Account not found")
    db.delete(fa)
    db.commit()
    return None


@router.post("/accounts/financial/{account_id}/balance", response_model=FinancialAccountOut)
def set_balance(
    account_id: int,
    payload: BalanceIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    fa = db.scalar(select(FinancialAccount).where(FinancialAccount.id == account_id, FinancialAccount.user_id == user.id))
    if fa is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Account not found")
    db.add(AccountBalance(
        financial_account_id=fa.id, balance=payload.balance, as_of=payload.as_of,
        is_confirmed=payload.is_confirmed, source=payload.source,
    ))
    db.commit()
    return _fa_out(db, fa)


# ---------- payment apps ----------
@router.get("/accounts/apps", response_model=list[PaymentAppOut])
def list_payment_apps(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    out = []
    for app in db.scalars(select(PaymentApp).where(PaymentApp.user_id == user.id).order_by(PaymentApp.id)).all():
        fa = db.get(FinancialAccount, app.financial_account_id) if app.financial_account_id else None
        out.append(PaymentAppOut(
            id=app.id, name=app.name, financial_account_id=app.financial_account_id,
            financial_account_name=fa.name if fa else None,
            is_bank_linked=app.is_bank_linked, is_active=app.is_active,
        ))
    return out


@router.post("/accounts/apps", response_model=PaymentAppOut, status_code=201)
def create_payment_app(
    payload: PaymentAppIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if payload.financial_account_id is not None:
        fa = db.scalar(select(FinancialAccount).where(
            FinancialAccount.id == payload.financial_account_id, FinancialAccount.user_id == user.id))
        if fa is None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "financial_account_id not found")
    app = PaymentApp(
        user_id=user.id, name=payload.name, financial_account_id=payload.financial_account_id,
        is_bank_linked=payload.is_bank_linked,
    )
    db.add(app)
    db.commit()
    db.refresh(app)
    return PaymentAppOut(
        id=app.id, name=app.name, financial_account_id=app.financial_account_id,
        financial_account_name=None, is_bank_linked=app.is_bank_linked, is_active=app.is_active,
    )


@router.delete("/accounts/apps/{app_id}", status_code=204)
def delete_payment_app(app_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    app = db.scalar(select(PaymentApp).where(PaymentApp.id == app_id, PaymentApp.user_id == user.id))
    if app is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "App not found")
    db.delete(app)
    db.commit()
    return None
