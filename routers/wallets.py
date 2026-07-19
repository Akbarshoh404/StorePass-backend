from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session, joinedload

import models
from database import get_db
from security import require_role

router = APIRouter(prefix="/wallets", tags=["wallets"])

MAX_PAGE_SIZE = 200


@router.get("/mine")
def my_wallets(
    skip: int = 0,
    limit: int = Query(100, le=MAX_PAGE_SIZE),
    customer: models.User = Depends(require_role("customer")),
    db: Session = Depends(get_db),
):
    # joinedload (not just .join(), which only adds a filter join and doesn't
    # populate w.shop) — otherwise every w.shop.name access below is its own query.
    wallets = (
        db.query(models.Wallet)
        .options(joinedload(models.Wallet.shop))
        .filter(models.Wallet.customer_id == customer.id, models.Wallet.balance > 0)
        .order_by(models.Wallet.balance.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    return [
        {
            "shop_id": w.shop_id,
            "shop_name": w.shop.name,
            "shop_category": w.shop.category,
            "balance": w.balance,
        }
        for w in wallets
    ]
