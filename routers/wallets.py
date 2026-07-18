from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

import models
from database import get_db
from security import require_role

router = APIRouter(prefix="/wallets", tags=["wallets"])


@router.get("/mine")
def my_wallets(
    customer: models.User = Depends(require_role("customer")),
    db: Session = Depends(get_db),
):
    wallets = (
        db.query(models.Wallet)
        .filter(models.Wallet.customer_id == customer.id, models.Wallet.balance > 0)
        .join(models.Shop)
        .order_by(models.Wallet.balance.desc())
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
