import models


def principal_out(principal) -> dict:
    """Normalizes a User (admin/customer) or a Shop into one shape the frontend
    can treat uniformly as "the logged-in identity"."""
    if isinstance(principal, models.Shop):
        return {
            "id": principal.id,
            "name": principal.name,
            "contact": principal.contact,
            "role": "shop",
            "category": principal.category,
            "description": principal.description,
            "logo_url": principal.logo_url,
            "address": principal.address,
            "phone": principal.phone,
            "hours": principal.hours,
            "cashback_rate": principal.cashback_rate,
            "is_active": principal.is_active,
            "has_password": principal.has_password,
        }
    return {
        "id": principal.id,
        "name": principal.name,
        "contact": principal.contact,
        "role": principal.role.value,
        "has_password": principal.has_password,
    }


def shop_out(shop: models.Shop, wallet_balance: float | None = None) -> dict:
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
    }
    if wallet_balance is not None:
        data["wallet_balance"] = wallet_balance
    return data


def transaction_out(t: models.Transaction) -> dict:
    return {
        "id": t.id,
        "shop_id": t.shop_id,
        "shop_name": t.shop.name if t.shop else None,
        "amount": t.amount,
        "cashback_amount": t.cashback_amount,
        "status": t.status.value,
        "created_at": t.created_at.isoformat(),
        "claimed_at": t.claimed_at.isoformat() if t.claimed_at else None,
        "has_review": t.review is not None,
    }


def review_out(r: models.Review) -> dict:
    return {
        "id": r.id,
        "shop_id": r.shop_id,
        "customer_id": r.customer_id,
        "customer_name": r.customer.name if r.customer else None,
        "rating": r.rating,
        "comment": r.comment,
        "created_at": r.created_at.isoformat(),
    }
