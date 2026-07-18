from typing import Optional

from fastapi import APIRouter, Depends, Form, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session

import models
from config import DEFAULT_CASHBACK_RATE
from database import get_db
from security import hash_password, require_role
from serializers import review_out, transaction_out

router = APIRouter(prefix="/admin", tags=["admin"])
_require_admin = require_role("admin")


@router.post("/shops")
def create_shop(
    name: str = Form(...),
    category: str = Form(...),
    contact: str = Form(...),
    password: str = Form(...),
    description: str = Form(""),
    cashback_rate: float = Form(DEFAULT_CASHBACK_RATE),
    _admin: models.User = Depends(_require_admin),
    db: Session = Depends(get_db),
):
    existing_user = db.query(models.User).filter(models.User.contact == contact).first()
    existing_shop = db.query(models.Shop).filter(models.Shop.contact == contact).first()
    if existing_user or existing_shop:
        raise HTTPException(status_code=400, detail="An account with that contact already exists")
    if cashback_rate < 0 or cashback_rate > 1:
        raise HTTPException(status_code=400, detail="Cashback rate must be between 0 and 1")

    shop = models.Shop(
        name=name,
        category=category,
        contact=contact,
        hashed_password=hash_password(password),
        description=description,
        cashback_rate=cashback_rate,
    )
    db.add(shop)
    db.commit()
    db.refresh(shop)
    return _shop_admin_out(db, shop)


@router.patch("/shops/{shop_id}")
def update_shop(
    shop_id: int,
    name: Optional[str] = Form(None),
    category: Optional[str] = Form(None),
    description: Optional[str] = Form(None),
    cashback_rate: Optional[float] = Form(None),
    is_active: Optional[bool] = Form(None),
    _admin: models.User = Depends(_require_admin),
    db: Session = Depends(get_db),
):
    shop = db.query(models.Shop).filter(models.Shop.id == shop_id).first()
    if not shop:
        raise HTTPException(status_code=404, detail="Shop not found")

    if name is not None:
        shop.name = name
    if category is not None:
        shop.category = category
    if description is not None:
        shop.description = description
    if cashback_rate is not None:
        if cashback_rate < 0 or cashback_rate > 1:
            raise HTTPException(status_code=400, detail="Cashback rate must be between 0 and 1")
        shop.cashback_rate = cashback_rate
    if is_active is not None:
        shop.is_active = is_active

    db.commit()
    db.refresh(shop)
    return _shop_admin_out(db, shop)


def _shop_admin_out(db: Session, shop: models.Shop) -> dict:
    total_transactions = db.query(models.Transaction).filter(models.Transaction.shop_id == shop.id).count()
    total_cashback = (
        db.query(func.sum(models.Transaction.cashback_amount))
        .filter(models.Transaction.shop_id == shop.id, models.Transaction.status == models.TransactionStatus.claimed)
        .scalar()
    )
    avg_rating = db.query(func.avg(models.Review.rating)).filter(models.Review.shop_id == shop.id).scalar()

    return {
        "id": shop.id,
        "name": shop.name,
        "category": shop.category,
        "description": shop.description,
        "contact": shop.contact,
        "cashback_rate": shop.cashback_rate,
        "is_active": shop.is_active,
        "created_at": shop.created_at.isoformat(),
        "total_transactions": total_transactions,
        "total_cashback_issued": round(total_cashback, 2) if total_cashback is not None else 0.0,
        "average_rating": round(avg_rating, 2) if avg_rating is not None else None,
    }


@router.get("/shops")
def list_shops(_admin: models.User = Depends(_require_admin), db: Session = Depends(get_db)):
    shops = db.query(models.Shop).order_by(models.Shop.created_at.desc()).all()
    return [_shop_admin_out(db, shop) for shop in shops]


@router.get("/customers")
def list_customers(_admin: models.User = Depends(_require_admin), db: Session = Depends(get_db)):
    customers = db.query(models.User).filter(models.User.role == models.UserRole.customer).order_by(models.User.created_at.desc()).all()
    out = []
    for customer in customers:
        total_balance = (
            db.query(func.sum(models.Wallet.balance)).filter(models.Wallet.customer_id == customer.id).scalar()
        )
        wallet_count = db.query(models.Wallet).filter(models.Wallet.customer_id == customer.id, models.Wallet.balance > 0).count()
        out.append(
            {
                "id": customer.id,
                "name": customer.name,
                "contact": customer.contact,
                "created_at": customer.created_at.isoformat(),
                "total_balance": round(total_balance, 2) if total_balance is not None else 0.0,
                "wallet_count": wallet_count,
            }
        )
    return out


@router.get("/transactions")
def list_transactions(
    shop_id: Optional[int] = None,
    _admin: models.User = Depends(_require_admin),
    db: Session = Depends(get_db),
):
    query = db.query(models.Transaction)
    if shop_id is not None:
        query = query.filter(models.Transaction.shop_id == shop_id)
    txns = query.order_by(models.Transaction.created_at.desc()).all()
    return [
        {
            **transaction_out(t),
            "customer_name": t.customer.name if t.customer else None,
        }
        for t in txns
    ]


@router.get("/reviews")
def list_reviews(
    shop_id: Optional[int] = None,
    _admin: models.User = Depends(_require_admin),
    db: Session = Depends(get_db),
):
    query = db.query(models.Review)
    if shop_id is not None:
        query = query.filter(models.Review.shop_id == shop_id)
    reviews = query.order_by(models.Review.created_at.desc()).all()
    return [
        {
            **review_out(r),
            "shop_name": r.shop.name if r.shop else None,
        }
        for r in reviews
    ]


@router.delete("/reviews/{review_id}")
def delete_review(
    review_id: int,
    _admin: models.User = Depends(_require_admin),
    db: Session = Depends(get_db),
):
    review = db.query(models.Review).filter(models.Review.id == review_id).first()
    if not review:
        raise HTTPException(status_code=404, detail="Review not found")
    db.delete(review)
    db.commit()
    return {"ok": True}
