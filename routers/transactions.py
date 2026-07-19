import datetime
import io

import qrcode
from fastapi import APIRouter, Depends, Form, HTTPException, Query
from fastapi.responses import Response
from sqlalchemy.orm import Session, joinedload

import models
from database import get_db
from security import generate_qr_token, require_role
from serializers import transaction_out

router = APIRouter(prefix="/transactions", tags=["transactions"])

MAX_PAGE_SIZE = 200


@router.post("/create")
def create_transaction(
    amount: float = Form(...),
    shop: models.Shop = Depends(require_role("shop")),
    db: Session = Depends(get_db),
):
    if amount <= 0:
        raise HTTPException(status_code=400, detail="Amount must be positive")

    txn = models.Transaction(
        shop_id=shop.id,
        amount=amount,
        cashback_amount=round(amount * shop.cashback_rate, 2),
        qr_token=generate_qr_token(),
        status=models.TransactionStatus.pending,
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
    txn = db.query(models.Transaction).filter(models.Transaction.qr_token == qr_token).first()
    if not txn:
        raise HTTPException(status_code=404, detail="QR code not found")
    if txn.status != models.TransactionStatus.pending:
        raise HTTPException(status_code=400, detail="This QR code has already been claimed")

    txn.customer_id = customer.id
    txn.status = models.TransactionStatus.claimed
    txn.claimed_at = datetime.datetime.utcnow()

    wallet = (
        db.query(models.Wallet)
        .filter(models.Wallet.customer_id == customer.id, models.Wallet.shop_id == txn.shop_id)
        .first()
    )
    if not wallet:
        wallet = models.Wallet(customer_id=customer.id, shop_id=txn.shop_id, balance=0.0)
        db.add(wallet)
    wallet.balance += txn.cashback_amount

    db.commit()
    db.refresh(txn)
    db.refresh(wallet)

    return {
        "transaction_id": txn.id,
        "shop_id": txn.shop_id,
        "shop_name": txn.shop.name,
        "amount": txn.amount,
        "cashback_amount": txn.cashback_amount,
        "wallet_balance": wallet.balance,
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
