import datetime

from fastapi import APIRouter, Depends, Form, HTTPException
from sqlalchemy.orm import Session

import models
from database import get_db
from security import require_role
from serializers import review_out

router = APIRouter(prefix="/reviews", tags=["reviews"])


@router.post("")
def create_review(
    transaction_id: int = Form(...),
    rating: int = Form(...),
    comment: str = Form(None),
    customer: models.User = Depends(require_role("customer")),
    db: Session = Depends(get_db),
):
    if rating < 1 or rating > 5:
        raise HTTPException(status_code=400, detail="Rating must be between 1 and 5")

    txn = db.query(models.Transaction).filter(models.Transaction.id == transaction_id).first()
    if not txn or txn.customer_id != customer.id:
        raise HTTPException(status_code=404, detail="Transaction not found")
    if txn.status != models.TransactionStatus.claimed:
        raise HTTPException(status_code=400, detail="Only claimed transactions can be reviewed")
    if txn.review is not None:
        raise HTTPException(status_code=400, detail="This visit has already been reviewed")

    review = models.Review(
        shop_id=txn.shop_id,
        customer_id=customer.id,
        transaction_id=txn.id,
        rating=rating,
        comment=(comment or "").strip() or None,
    )
    db.add(review)
    db.commit()
    db.refresh(review)
    return review_out(review)


@router.post("/{review_id}/reply")
def reply_to_review(
    review_id: int,
    reply: str = Form(...),
    shop: models.Shop = Depends(require_role("shop")),
    db: Session = Depends(get_db),
):
    review = (
        db.query(models.Review)
        .filter(models.Review.id == review_id, models.Review.shop_id == shop.id)
        .first()
    )
    if not review:
        raise HTTPException(status_code=404, detail="Review not found")

    reply = reply.strip()
    if not reply:
        raise HTTPException(status_code=400, detail="Reply cannot be empty")

    review.shop_reply = reply
    review.shop_reply_at = datetime.datetime.utcnow()
    db.commit()
    db.refresh(review)
    return review_out(review)
