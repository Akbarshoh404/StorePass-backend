from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session, joinedload

import models
from database import get_db
from security import require_role
from serializers import money, wallet_entry_out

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
            "balance": money(w.balance),
        }
        for w in wallets
    ]


@router.get("/{shop_id}/entries")
def wallet_entries(
    shop_id: int,
    skip: int = 0,
    limit: int = Query(50, le=MAX_PAGE_SIZE),
    customer: models.User = Depends(require_role("customer")),
    db: Session = Depends(get_db),
):
    """The ledger behind a wallet's balance — every earn/redeem/adjustment
    that produced it, for a shop's wallet belonging to the logged-in customer."""
    wallet = (
        db.query(models.Wallet)
        .filter(models.Wallet.customer_id == customer.id, models.Wallet.shop_id == shop_id)
        .first()
    )
    if not wallet:
        raise HTTPException(status_code=404, detail="No wallet at this shop yet")

    entries = (
        db.query(models.WalletEntry)
        .filter(models.WalletEntry.wallet_id == wallet.id)
        .order_by(models.WalletEntry.created_at.desc())
        .offset(skip)
        .limit(limit)
        .all()
    )
    return [wallet_entry_out(e) for e in entries]
