import csv
import io
import logging
from datetime import datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, UploadFile
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database.connection import get_db
from app.database.models import Category, ScannedEmail, Transaction, User
from app.schemas import TransactionIn, TransactionOut, TransactionUpdate
from app.services import file_extractor
from app.services.category_service import CATEGORIES, suggest_category, validate_candidate

log = logging.getLogger("tx")
router = APIRouter(prefix="/api/transactions", tags=["transactions"])

_DATE_FORMATS = [
    "%d-%m-%Y %H.%M", "%d-%m-%Y %H:%M", "%d/%m/%Y %H.%M", "%d/%m/%Y %H:%M",
    "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M",
    "%Y-%m-%d", "%m-%d-%Y", "%d %b %Y", "%d %B %Y", "%d-%b-%Y",
]


def _parse_datetime(value):
    """Parse bank-statement dates: DD-MM-YYYY, DD/MM/YYYY, ISO, '01-01-2026 11.19', etc."""
    import pandas as pd
    if value is None:
        return None
    s = str(value).strip()
    if not s or s.lower() == "nan":
        return None
    # Excel serial numbers
    try:
        f = float(s)
        if 20000 < f < 80000:  # plausible Excel date serial
            return pd.to_datetime(f, unit="D", origin="1899-12-30").to_pydatetime()
    except (ValueError, TypeError):
        pass
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    parsed = pd.to_datetime(s, errors="coerce", dayfirst=True)
    return None if pd.isna(parsed) else parsed.to_pydatetime()


@router.get("", response_model=list[TransactionOut])
def list_transactions(
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
    q: str | None = Query(None),
    category: str | None = Query(None),
    direction: str | None = Query(None),
    source: str | None = Query(None),
    date_from: datetime | None = Query(None),
    date_to: datetime | None = Query(None),
    verified: bool | None = Query(None),
    is_bill: bool | None = Query(None),
    sort_by: Literal["date", "amount", "category", "merchant", "source"] = "date",
    sort_dir: Literal["asc", "desc"] = "desc",
    limit: int = Query(200, le=1000),
    offset: int = 0,
):
    stmt = select(Transaction).where(Transaction.user_id == user.id)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(
            Transaction.merchant.ilike(like),
            Transaction.counterparty.ilike(like),
            Transaction.tx_ref.ilike(like),
            Transaction.payment_app.ilike(like),
        ))
    if category:
        stmt = stmt.where(Transaction.category == category)
    if direction in ("debit", "credit"):
        stmt = stmt.where(Transaction.direction == direction)
    if source in ("gmail", "csv", "manual"):
        stmt = stmt.where(Transaction.source == source)
    if verified is not None:
        stmt = stmt.where(Transaction.verified == verified)
    if is_bill is not None:
        stmt = stmt.where(Transaction.is_bill == is_bill)
    if date_from:
        stmt = stmt.where(Transaction.txn_at >= date_from)
    if date_to:
        stmt = stmt.where(Transaction.txn_at <= date_to)

    col = {
        "date": Transaction.txn_at,
        "amount": Transaction.amount,
        "category": Transaction.category,
        "merchant": Transaction.merchant,
        "source": Transaction.source,
    }[sort_by]
    stmt = stmt.order_by(col.asc() if sort_dir == "asc" else col.desc())
    stmt = stmt.limit(limit).offset(offset)
    return db.scalars(stmt).all()


@router.post("", response_model=TransactionOut, status_code=201)
def add_manual(body: TransactionIn, user: User = Depends(get_current_user),
               db: Session = Depends(get_db)):
    """Manual entry — always enabled."""
    val = validate_candidate(body.amount, body.txn_at, body.direction)
    if not val.ok:
        raise HTTPException(422, val.reason)
    text = " ".join(filter(None, [body.merchant, body.counterparty]))
    category = body.category if body.category in CATEGORIES else suggest_category(text, body.direction)
    txn = Transaction(
        user_id=user.id, source="manual", direction=body.direction,
        amount=body.amount, merchant=body.merchant, counterparty=body.counterparty,
        category=category, predicted_category=category, tx_ref=body.tx_ref,
        payment_app=body.payment_app,
        txn_at=body.txn_at, verified=True, note=body.note,
    )
    db.add(txn)
    db.commit()
    db.refresh(txn)
    return txn


@router.patch("/{txn_id}", response_model=TransactionOut)
def update_transaction(txn_id: int, body: TransactionUpdate,
                       user: User = Depends(get_current_user),
                       db: Session = Depends(get_db)):
    """Edit category/merchant/note — category may be changed any number of times."""
    txn = db.scalar(select(Transaction).where(Transaction.id == txn_id, Transaction.user_id == user.id))
    if not txn:
        raise HTTPException(404, "Transaction not found")
    if body.category is not None:
        if body.category not in CATEGORIES:
            raise HTTPException(422, f"Invalid category. Allowed: {', '.join(CATEGORIES)}")
        txn.category = body.category
    if body.merchant is not None:
        txn.merchant = body.merchant
    if body.note is not None:
        txn.note = body.note
    if body.is_bill is not None:
        txn.is_bill = body.is_bill
    db.commit()
    db.refresh(txn)
    return txn


@router.delete("/{txn_id}", status_code=204)
def delete_transaction(txn_id: int, user: User = Depends(get_current_user),
                       db: Session = Depends(get_db)):
    txn = db.scalar(select(Transaction).where(Transaction.id == txn_id, Transaction.user_id == user.id))
    if not txn:
        raise HTTPException(404, "Transaction not found")
    db.delete(txn)
    db.commit()


@router.post("/extract")
async def extract_receipt(file: UploadFile,
                          user: User = Depends(get_current_user),
                          db: Session = Depends(get_db)):
    """Extract transactions from a receipt image/PDF/DOCX via local Ollama VL model."""
    data = await file.read()
    if not data:
        raise HTTPException(422, "Empty file")
    if len(data) > 15_000_000:
        raise HTTPException(413, "File too large (max 15 MB)")
    try:
        items = await file_extractor.extract_from_file(file.filename or "receipt.png", data)
    except ValueError as e:
        raise HTTPException(422, str(e))
    except Exception as e:
        log.warning("extract failed: %s", e)
        raise HTTPException(502, "Extraction failed — is Ollama running with qwen3-vl:2b?")

    # Dedupe against existing transactions: UTR match, or same day + amount + merchant.
    rows = db.execute(
        select(Transaction.tx_ref, Transaction.txn_at, Transaction.amount, Transaction.merchant)
        .where(Transaction.user_id == user.id)
    ).all()

    def is_dup(it):
        utr = (it.get("utr") or "").strip().lower()
        amt = it.get("amount")
        dt = _parse_datetime(it.get("date"))
        mer = (it.get("merchant") or "").strip().lower()
        for ref, txn_at, eamt, emer in rows:
            try:
                if utr and ref and utr == str(ref).strip().lower():
                    return True
                if (dt and txn_at and abs((txn_at - dt).days) <= 1
                        and eamt is not None and amt is not None
                        and abs(float(eamt) - float(amt)) < 0.01
                        and mer and (emer or "").strip().lower() == mer):
                    return True
            except (TypeError, ValueError):
                continue
        return False

    out = []
    for it in items:
        it["txn_at"] = (_parse_datetime(it.get("date")) or datetime.utcnow()).isoformat()
        it["duplicate"] = is_dup(it)
        out.append(it)
    return {"transactions": out, "total_found": len(out)}


@router.get("/categories")
def list_categories():
    return {"categories": CATEGORIES}


# ---------- CSV / Excel import (always enabled, same validation pipeline) ----------

@router.post("/import", status_code=201)
async def import_file(file: UploadFile, user: User = Depends(get_current_user),
                      db: Session = Depends(get_db)):
    """Upload .csv/.xlsx of transactions. Columns (any order, header required):
    date, amount, direction(debit/credit), merchant, category, note, tx_ref.
    Duplicates and incomplete rows are skipped, never overwrite."""
    import pandas as pd

    raw = await file.read()
    fname = (file.filename or "").lower()
    log.info("import file=%s size=%d bytes", fname, len(raw))
    try:
        if fname.endswith((".xlsx", ".xls")):
            df = pd.read_excel(io.BytesIO(raw))
        elif fname.endswith(".ods"):
            df = pd.read_excel(io.BytesIO(raw), engine="odf")
        else:
            # try utf-8 then fall back to common Indian-bank encodings
            for enc in ("utf-8-sig", "utf-8", "latin-1", "cp1252"):
                try:
                    df = pd.read_csv(io.BytesIO(raw), encoding=enc)
                    break
                except UnicodeDecodeError:
                    continue
            else:
                df = pd.read_csv(io.BytesIO(raw), encoding="utf-8", on_bad_lines="skip")
    except Exception as e:
        log.warning("import parse failed for %s: %s", fname, e)
        raise HTTPException(400, f"Could not parse file: {e}")

    df.columns = [str(c).strip().lower().replace(" ", "_") for c in df.columns]
    col_map = {
        "date": ["date", "txn_date", "transaction_date", "time", "value_date", "transaction_date_time", "txndate"],
        "amount": ["amount", "amt", "value", "rs", "inr", "transaction_amount"],
        "debit_amount": ["debit", "debit_amount", "withdrawal", "withdrawal_amount", "dr", "money_out"],
        "credit_amount": ["credit", "credit_amount", "deposit", "deposit_amount", "cr", "money_in"],
        "direction": ["direction", "type", "dr_cr", "debit_credit", "transaction_type"],
        "merchant": ["merchant", "payee", "paid_to", "description", "details", "narration", "transaction_details", "particulars", "remarks"],
        "category": ["category", "cat"],
        "note": ["note", "notes"],
        "tx_ref": ["tx_ref", "reference", "utr", "transaction_id", "ref", "reference_no", "transaction_ref"],
        "payment_app": ["payment_app", "payment_mode", "mode", "paid_via", "channel", "instrument"],
    }
    resolved: dict[str, str] = {}
    for target, aliases in col_map.items():
        for c in df.columns:
            if c in aliases:
                resolved[target] = c
                break
    # Required: date + amount + direction info (a direction column, or debit/credit split columns).
    # Anything missing -> reject the whole file with a clear reason.
    missing = []
    if "date" not in resolved:
        missing.append("date")
    split_mode = "amount" not in resolved and (
        "debit_amount" in resolved or "credit_amount" in resolved
    )
    if "amount" not in resolved and not split_mode:
        missing.append("amount (or debit/credit amount columns)")
    if "direction" not in resolved and not split_mode:
        missing.append("direction (debit/credit/type column, or debit+credit amount columns)")
    if missing:
        raise HTTPException(400, "File rejected — missing required column(s): " + ", ".join(missing))

    imported = skipped = 0
    errors: list[str] = []
    for i, row in df.iterrows():
        try:
            if split_mode:
                debit = credit = None
                if "debit_amount" in resolved:
                    try:
                        debit = float(str(row[resolved["debit_amount"]]).replace(",", "").replace("₹", "").strip())
                    except Exception:
                        debit = None
                if "credit_amount" in resolved:
                    try:
                        credit = float(str(row[resolved["credit_amount"]]).replace(",", "").replace("₹", "").strip())
                    except Exception:
                        credit = None
                if debit and debit > 0:
                    amount, direction = debit, "debit"
                elif credit and credit > 0:
                    amount, direction = credit, "credit"
                else:
                    skipped += 1
                    continue
            else:
                amount = float(str(row[resolved["amount"]]).replace(",", "").replace("₹", "").strip())
                direction = "debit"  # refined from direction column below
        except Exception:
            skipped += 1
            continue
        raw_date = row[resolved["date"]]
        txn_at = _parse_datetime(raw_date)
        if txn_at is None:
            skipped += 1
            continue
        if not split_mode:
            direction_raw = str(row.get(resolved["direction"], "")).lower() if "direction" in resolved else ""
            tokens = set(direction_raw.replace("/", " ").replace("-", " ").split())
            direction = "credit" if tokens & {"credit", "cr", "in", "received", "deposit"} else "debit"
        merchant = str(row.get(resolved.get("merchant", ""), "")) if "merchant" in resolved else None
        merchant = merchant if merchant and merchant.lower() != "nan" else None
        category = str(row.get(resolved.get("category", ""), "")) if "category" in resolved else None
        category = category if category and category.lower() != "nan" else None
        note = str(row.get(resolved.get("note", ""), "")) if "note" in resolved else None
        tx_ref = str(row.get(resolved.get("tx_ref", ""), "")) if "tx_ref" in resolved else None
        tx_ref = tx_ref if tx_ref and tx_ref.lower() != "nan" else None
        pay_app = str(row.get(resolved.get("payment_app", ""), "")) if "payment_app" in resolved else None
        pay_app = pay_app if pay_app and pay_app.lower() != "nan" else None

        val = validate_candidate(amount, txn_at, direction)
        if not val.ok:
            skipped += 1
            continue

        # dedupe: same tx_ref+amount, or same merchant+amount+date
        dup = db.scalar(
            select(Transaction.id).where(
                Transaction.user_id == user.id,
                Transaction.amount == amount,
                Transaction.txn_at == txn_at,
                or_(Transaction.merchant == merchant, Transaction.tx_ref == tx_ref),
            ).limit(1)
        )
        if dup:
            skipped += 1
            continue

        cat = category if category in CATEGORIES else suggest_category(
            " ".join(filter(None, [merchant, note or ""])), direction)
        db.add(Transaction(
            user_id=user.id, source="csv", direction=direction, amount=amount,
            merchant=merchant, category=cat, predicted_category=cat,
            payment_app=pay_app,
            tx_ref=tx_ref, txn_at=txn_at, verified=True,
            note=note if note and note.lower() != "nan" else None,
        ))
        imported += 1
        if imported % 200 == 0:
            db.commit()
    db.commit()
    return {"imported": imported, "skipped": skipped, "errors": errors[:20]}
