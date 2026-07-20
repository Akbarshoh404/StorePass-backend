from typing import Optional

from fastapi import APIRouter, Depends, Form, HTTPException, Query
from sqlalchemy import func
from sqlalchemy.orm import Session

import models
from database import get_db
from security import Principal, get_current_principal, require_role
from serializers import money, review_out, transaction_out

router = APIRouter(prefix="/shops", tags=["shops"])

MAX_PAGE_SIZE = 200


def _shop_stats(db: Session, shop_id: int) -> dict:
    avg_rating = (
        db.query(func.avg(models.Review.rating)).filter(models.Review.shop_id == shop_id).scalar()
    )
    review_count = db.query(models.Review).filter(models.Review.shop_id == shop_id).count()
    return {
        "average_rating": round(avg_rating, 2) if avg_rating is not None else None,
        "review_count": review_count,
    }


def _wallet_balance(db: Session, customer_id: int, shop_id: int) -> float:
    wallet = (
        db.query(models.Wallet)
        .filter(models.Wallet.customer_id == customer_id, models.Wallet.shop_id == shop_id)
        .first()
    )
    return money(wallet.balance) if wallet else 0.0


@router.get("")
def list_shops(
    skip: int = 0,
    limit: int = Query(100, le=MAX_PAGE_SIZE),
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    shops = (
        db.query(models.Shop)
        .filter(models.Shop.is_active.is_(True))
        .order_by(models.Shop.name)
        .offset(skip)
        .limit(limit)
        .all()
    )
    shop_ids = [s.id for s in shops]
    is_customer = principal is not None and not isinstance(principal, models.Shop) and principal.role.value == "customer"

    # One grouped query per stat across the whole page instead of per-shop queries.
    avg_ratings = dict(
        db.query(models.Review.shop_id, func.avg(models.Review.rating))
        .filter(models.Review.shop_id.in_(shop_ids))
        .group_by(models.Review.shop_id)
        .all()
    )
    review_counts = dict(
        db.query(models.Review.shop_id, func.count(models.Review.id))
        .filter(models.Review.shop_id.in_(shop_ids))
        .group_by(models.Review.shop_id)
        .all()
    )
    wallet_balances = {}
    if is_customer:
        wallet_balances = dict(
            db.query(models.Wallet.shop_id, models.Wallet.balance)
            .filter(models.Wallet.customer_id == principal.id, models.Wallet.shop_id.in_(shop_ids))
            .all()
        )

    out = []
    for shop in shops:
        entry = {
            "id": shop.id,
            "name": shop.name,
            "category": shop.category,
            "description": shop.description,
            "logo_url": shop.logo_url,
            "cashback_rate": shop.cashback_rate,
            "average_rating": round(avg_ratings[shop.id], 2) if avg_ratings.get(shop.id) is not None else None,
            "review_count": review_counts.get(shop.id, 0),
        }
        if is_customer:
            entry["wallet_balance"] = money(wallet_balances.get(shop.id, 0.0))
        out.append(entry)
    return out


@router.patch("/me")
def update_my_shop(
    name: Optional[str] = Form(None),
    category: Optional[str] = Form(None),
    description: Optional[str] = Form(None),
    logo_url: Optional[str] = Form(None),
    address: Optional[str] = Form(None),
    phone: Optional[str] = Form(None),
    hours: Optional[str] = Form(None),
    shop: models.Shop = Depends(require_role("shop")),
    db: Session = Depends(get_db),
):
    """Self-service profile editing — a shop no longer needs the admin to
    change its own name/description/logo/contact info. Cashback rate and
    is_active stay admin-only (they affect money and platform standing)."""
    if name is not None:
        name = name.strip()
        if not name:
            raise HTTPException(status_code=400, detail="Name cannot be empty")
        shop.name = name
    if category is not None:
        category = category.strip()
        if not category:
            raise HTTPException(status_code=400, detail="Category cannot be empty")
        shop.category = category
    if description is not None:
        shop.description = description
    if logo_url is not None:
        shop.logo_url = logo_url
    if address is not None:
        shop.address = address
    if phone is not None:
        shop.phone = phone
    if hours is not None:
        shop.hours = hours

    db.commit()
    db.refresh(shop)
    return {
        "id": shop.id,
        "name": shop.name,
        "category": shop.category,
        "description": shop.description,
        "logo_url": shop.logo_url,
        "address": shop.address,
        "phone": shop.phone,
        "hours": shop.hours,
        "cashback_rate": shop.cashback_rate,
        "is_active": shop.is_active,
    }


@router.get("/{shop_id}")
def shop_detail(
    shop_id: int,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
):
    shop = db.query(models.Shop).filter(models.Shop.id == shop_id).first()
    if not shop:
        raise HTTPException(status_code=404, detail="Shop not found")

    data = {
        "id": shop.id,
        "name": shop.name,
        "category": shop.category,
        "description": shop.description,
        "logo_url": shop.logo_url,
        "address": shop.address,
        "phone": shop.phone,
        "hours": shop.hours,
        "cashback_rate": shop.cashback_rate,
        "is_active": shop.is_active,
        **_shop_stats(db, shop.id),
    }

    is_customer = principal is not None and not isinstance(principal, models.Shop) and principal.role.value == "customer"
    if is_customer:
        data["wallet_balance"] = _wallet_balance(db, principal.id, shop.id)
        my_txns = (
            db.query(models.Transaction)
            .filter(models.Transaction.shop_id == shop.id, models.Transaction.customer_id == principal.id)
            .order_by(models.Transaction.claimed_at.desc())
            .all()
        )
        data["my_transactions"] = [transaction_out(t) for t in my_txns]

    return data


@router.get("/{shop_id}/reviews")
def shop_reviews(
    shop_id: int,
    skip: int = 0,
    limit: int = Query(100, le=MAX_PAGE_SIZE),
    db: Session = Depends(get_db),
):
    shop = db.query(models.Shop).filter(models.Shop.id == shop_id).first()
    if not shop:
        raise HTTPException(status_code=404, detail="Shop not found")
    reviews = (
        db.query(models.Review)
        .filter(models.Review.shop_id == shop_id)
        .order_by(models.Review.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    return [review_out(r) for r in reviews]
