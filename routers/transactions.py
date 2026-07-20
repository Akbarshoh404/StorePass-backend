import csv
import datetime
import decimal
import io

import qrcode
from fastapi import APIRouter, Depends, Form, HTTPException, Query
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

import models
from config import QR_EXPIRY_MINUTES
from database import get_db
from security import generate_qr_token, require_role
from serializers import money, transaction_out

router = APIRouter(prefix="/transactions", tags=["transactions"])

MAX_PAGE_SIZE = 200


def _to_money(value: float) -> decimal.Decimal:
    """Form(...) hands us a Python float — round-trip it through str() before
    building a Decimal so e.g. 12.1 doesn't carry float's binary-representation
    noise (12.099999999999999...) into a column meant to be exact."""
    return decimal.Decimal(str(value)).quantize(decimal.Decimal("0.01"), rounding=decimal.ROUND_HALF_UP)


@router.post("/create")
def create_transaction(
    amount: float = Form(...),
    shop: models.Shop = Depends(require_role("shop")),
    db: Session = Depends(get_db),
):
    if amount <= 0:
        raise HTTPException(status_code=400, detail="Amount must be positive")

    purchase_amount = _to_money(amount)
    cashback = (purchase_amount * decimal.Decimal(str(shop.cashback_rate))).quantize(
        decimal.Decimal("0.01"), rounding=decimal.ROUND_HALF_UP
    )

    txn = models.Transaction(
        shop_id=shop.id,
        kind=models.TransactionKind.earn,
        amount=purchase_amount,
        cashback_amount=cashback,
        qr_token=generate_qr_token(),
        status=models.TransactionStatus.pending,
        expires_at=datetime.datetime.utcnow() + datetime.timedelta(minutes=QR_EXPIRY_MINUTES),
    )
    db.add(txn)
    db.commit()
    db.refresh(txn)

    return {
        **transaction_out(txn),
        "qr_token": txn.qr_token,
        "qr_image_url": f"/transactions/qr/{txn.qr_token}",
    }


@router.post("/redeem")
def create_redemption(
    amount: float = Form(...),
    shop: models.Shop = Depends(require_role("shop")),
    db: Session = Depends(get_db),
):
    """Shop-initiated redemption QR — the mirror of /create. The customer's
    wallet isn't known yet (any customer could scan it), so the balance check
    happens at claim time, once we know who scanned it."""
    if amount <= 0:
        raise HTTPException(status_code=400, detail="Amount must be positive")

    redeem_amount = _to_money(amount)

    txn = models.Transaction(
        shop_id=shop.id,
        kind=models.TransactionKind.redeem,
        amount=redeem_amount,
        cashback_amount=decimal.Decimal("0.00"),
        qr_token=generate_qr_token(),
        status=models.TransactionStatus.pending,
        expires_at=datetime.datetime.utcnow() + datetime.timedelta(minutes=QR_EXPIRY_MINUTES),
    )
    db.add(txn)
    db.commit()
    db.refresh(txn)

    return {
        **transaction_out(txn),
        "qr_token": txn.qr_token,
        "qr_image_url": f"/transactions/qr/{txn.qr_token}",
    }


@router.get("/qr/{qr_token}")
def get_qr_image(qr_token: str, db: Session = Depends(get_db)):
    txn = db.query(models.Transaction).filter(models.Transaction.qr_token == qr_token).first()
    if not txn:
        raise HTTPException(status_code=404, detail="QR code not found")

    img = qrcode.make(qr_token)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return Response(content=buf.getvalue(), media_type="image/png")


@router.post("/claim")
def claim_transaction(
    qr_token: str = Form(...),
    customer: models.User = Depends(require_role("customer")),
    db: Session = Depends(get_db),
):
    # Row-locked so two concurrent claims of the same QR (or two claims that
    # would both touch this customer's wallet at this shop) can't both read
    # "pending"/the pre-update balance and double-credit or double-debit —
    # the second request blocks until the first commits, then sees the
    # already-claimed status and rejects cleanly.
    txn = (
        db.query(models.Transaction)
        .filter(models.Transaction.qr_token == qr_token)
        .with_for_update()
        .first()
    )
    if not txn:
        raise HTTPException(status_code=404, detail="QR code not found")
    if txn.status != models.TransactionStatus.pending:
        raise HTTPException(status_code=400, detail="This QR code has already been claimed")
    if txn.expires_at < datetime.datetime.utcnow():
        txn.status = models.TransactionStatus.voided
        db.commit()
        raise HTTPException(status_code=400, detail="This QR code has expired")

    wallet = (
        db.query(models.Wallet)
        .filter(models.Wallet.customer_id == customer.id, models.Wallet.shop_id == txn.shop_id)
        .with_for_update()
        .first()
    )
    if not wallet:
        wallet = models.Wallet(customer_id=customer.id, shop_id=txn.shop_id, balance=decimal.Decimal("0.00"))
        db.add(wallet)
        db.flush()

    if txn.kind == models.TransactionKind.redeem:
        if wallet.balance < txn.amount:
            raise HTTPException(status_code=400, detail="Not enough balance at this shop to redeem that amount")
        delta = -txn.amount
        entry_kind = models.WalletEntryKind.redeem
    else:
        delta = txn.cashback_amount
        entry_kind = models.WalletEntryKind.earn

    wallet.balance += delta

    txn.customer_id = customer.id
    txn.status = models.TransactionStatus.claimed
    txn.claimed_at = datetime.datetime.utcnow()

    db.add(
        models.WalletEntry(
            wallet_id=wallet.id,
            transaction_id=txn.id,
            kind=entry_kind,
            delta=delta,
            balance_after=wallet.balance,
        )
    )

    db.commit()
    db.refresh(txn)
    db.refresh(wallet)

    return {
        "transaction_id": txn.id,
        "kind": txn.kind.value,
        "shop_id": txn.shop_id,
        "shop_name": txn.shop.name,
        "amount": money(txn.amount),
        "cashback_amount": money(txn.cashback_amount),
        "wallet_balance": money(wallet.balance),
    }


@router.get("/mine")
def my_transactions(
    skip: int = 0,
    limit: int = Query(100, le=MAX_PAGE_SIZE),
    customer: models.User = Depends(require_role("customer")),
    db: Session = Depends(get_db),
):
    txns = (
        db.query(models.Transaction)
        .options(joinedload(models.Transaction.shop))
        .filter(models.Transaction.customer_id == customer.id)
        .order_by(models.Transaction.claimed_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    return [transaction_out(t) for t in txns]


@router.get("/shop-mine")
def shop_transactions(
    skip: int = 0,
    limit: int = Query(100, le=MAX_PAGE_SIZE),
    shop: models.Shop = Depends(require_role("shop")),
    db: Session = Depends(get_db),
):
    txns = (
        db.query(models.Transaction)
        .options(joinedload(models.Transaction.shop))
        .filter(models.Transaction.shop_id == shop.id)
        .order_by(models.Transaction.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    return [transaction_out(t) for t in txns]


@router.get("/shop-mine/analytics")
def shop_analytics(
    shop: models.Shop = Depends(require_role("shop")),
    db: Session = Depends(get_db),
):
    since = datetime.datetime.utcnow() - datetime.timedelta(days=30)

    daily = (
        db.query(
            func.date(models.Transaction.claimed_at).label("day"),
            func.sum(models.Transaction.amount).label("revenue"),
            func.sum(models.Transaction.cashback_amount).label("cashback"),
        )
        .filter(
            models.Transaction.shop_id == shop.id,
            models.Transaction.kind == models.TransactionKind.earn,
            models.Transaction.status == models.TransactionStatus.claimed,
            models.Transaction.claimed_at >= since,
        )
        .group_by(func.date(models.Transaction.claimed_at))
        .order_by(func.date(models.Transaction.claimed_at))
        .all()
    )

    generated = (
        db.query(models.Transaction)
        .filter(models.Transaction.shop_id == shop.id, models.Transaction.kind == models.TransactionKind.earn)
        .count()
    )
    claimed = (
        db.query(models.Transaction)
        .filter(
            models.Transaction.shop_id == shop.id,
            models.Transaction.kind == models.TransactionKind.earn,
            models.Transaction.status == models.TransactionStatus.claimed,
        )
        .count()
    )
    total_redeemed = (
        db.query(func.sum(models.Transaction.amount))
        .filter(
            models.Transaction.shop_id == shop.id,
            models.Transaction.kind == models.TransactionKind.redeem,
            models.Transaction.status == models.TransactionStatus.claimed,
        )
        .scalar()
    )

    customer_claim_counts = (
        db.query(models.Transaction.customer_id, func.count(models.Transaction.id))
        .filter(
            models.Transaction.shop_id == shop.id,
            models.Transaction.status == models.TransactionStatus.claimed,
            models.Transaction.customer_id.isnot(None),
        )
        .group_by(models.Transaction.customer_id)
        .all()
    )
    total_customers = len(customer_claim_counts)
    repeat_customers = sum(1 for _, count in customer_claim_counts if count > 1)

    return {
        "daily_revenue": [
            {"date": str(row.day), "revenue": money(row.revenue), "cashback": money(row.cashback)}
            for row in daily
            if row.day is not None
        ],
        "generated_count": generated,
        "claimed_count": claimed,
        "claim_rate": round(claimed / generated, 3) if generated else 0.0,
        "total_redeemed": money(total_redeemed),
        "total_customers": total_customers,
        "repeat_customers": repeat_customers,
        "repeat_customer_rate": round(repeat_customers / total_customers, 3) if total_customers else 0.0,
    }


@router.get("/shop-mine/export")
def export_shop_transactions(
    shop: models.Shop = Depends(require_role("shop")),
    db: Session = Depends(get_db),
):
    txns = (
        db.query(models.Transaction)
        .filter(models.Transaction.shop_id == shop.id)
        .order_by(models.Transaction.created_at.desc())
        .all()
    )
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "kind", "amount", "cashback_amount", "status", "created_at", "claimed_at"])
    for t in txns:
        writer.writerow(
            [
                t.id,
                t.kind.value,
                money(t.amount),
                money(t.cashback_amount),
                t.status.value,
                t.created_at.isoformat(),
                t.claimed_at.isoformat() if t.claimed_at else "",
            ]
        )
    buf.seek(0)
    filename = f"{shop.name.replace(' ', '_')}-transactions-{datetime.date.today().isoformat()}.csv"
    return StreamingResponse(
        buf,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/{transaction_id}/void")
def void_transaction(
    transaction_id: int,
    shop: models.Shop = Depends(require_role("shop")),
    db: Session = Depends(get_db),
):
    """Cancel a still-pending QR the shop generated by mistake (wrong amount,
    wrong customer, etc.) so it can no longer be claimed. Only pending
    transactions can be voided — once claimed, the wallet has already moved,
    and undoing that is a job for an admin balance adjustment, not this."""
    txn = (
        db.query(models.Transaction)
        .filter(models.Transaction.id == transaction_id, models.Transaction.shop_id == shop.id)
        .first()
    )
    if not txn:
        raise HTTPException(status_code=404, detail="Transaction not found")
    if txn.status != models.TransactionStatus.pending:
        raise HTTPException(status_code=400, detail="Only a pending (unclaimed) transaction can be voided")

    txn.status = models.TransactionStatus.voided
    db.commit()
    db.refresh(txn)
    return transaction_out(txn)
