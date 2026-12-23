"""Gmail account management: connect, list, verify, disconnect, sync state."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.connection import get_db
from app.database.models import GmailAccount, GmailSyncState, User
from app.schemas import GmailAccountCreate, GmailAccountOut, SyncStateOut, VerifyOut
from app.services import gmail_service

router = APIRouter(prefix="/gmail", tags=["gmail"])


@router.get("/accounts", response_model=list[GmailAccountOut])
def list_accounts(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return gmail_service.list_accounts(db, user.id)


@router.post("/accounts", response_model=GmailAccountOut, status_code=201)
def add_account(
    payload: GmailAccountCreate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        return gmail_service.add_account(db, user.id, payload.email_address, payload.is_primary)
    except gmail_service.GmailError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.delete("/accounts/{account_id}", status_code=204)
def remove_account(
    account_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        gmail_service.remove_account(db, user.id, account_id)
    except gmail_service.GmailError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return None


@router.post("/accounts/{account_id}/verify", response_model=VerifyOut)
def verify_account(
    account_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        acc, detail = gmail_service.verify_account(db, user.id, account_id)
    except gmail_service.GmailError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return VerifyOut(
        id=acc.id,
        verify_status=acc.verify_status.value if hasattr(acc.verify_status, "value") else acc.verify_status,
        verified_at=acc.verified_at,
        detail=detail,
    )


@router.get("/accounts/{account_id}/sync-state", response_model=SyncStateOut)
def sync_state(
    account_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    acc = db.scalar(select(GmailAccount).where(GmailAccount.id == account_id, GmailAccount.user_id == user.id))
    if acc is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Account not found")
    state = db.scalar(select(GmailSyncState).where(GmailSyncState.gmail_account_id == acc.id))
    if state is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No sync state")
    return SyncStateOut(
        gmail_account_id=acc.id,
        sync_status=state.sync_status,
        emails_examined=state.emails_examined,
        transactions_found=state.transactions_found,
        history_checkpoint=state.history_checkpoint,
        last_error=state.last_error,
    )
