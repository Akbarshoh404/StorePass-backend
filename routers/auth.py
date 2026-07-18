from fastapi import APIRouter, Depends, Form, HTTPException, Request
from sqlalchemy.orm import Session

import models
from database import get_db
from security import hash_password, set_session_principal, verify_password
from serializers import principal_out

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register")
def register(
    request: Request,
    name: str = Form(...),
    contact: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    """Customers self-register. Admin is seeded on first run; shop accounts are
    created only by the admin (see POST /admin/shops)."""
    existing_user = db.query(models.User).filter(models.User.contact == contact).first()
    existing_shop = db.query(models.Shop).filter(models.Shop.contact == contact).first()
    if existing_user or existing_shop:
        raise HTTPException(status_code=400, detail="An account with that phone/email already exists")

    new_user = models.User(
        name=name,
        contact=contact,
        hashed_password=hash_password(password),
        role=models.UserRole.customer,
    )
    db.add(new_user)
    db.commit()
    db.refresh(new_user)

    set_session_principal(request, new_user)
    return principal_out(new_user)


@router.post("/login")
def login(
    request: Request,
    contact: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    user = db.query(models.User).filter(models.User.contact == contact).first()
    if user and verify_password(password, user.hashed_password):
        set_session_principal(request, user)
        return principal_out(user)

    shop = db.query(models.Shop).filter(models.Shop.contact == contact).first()
    if shop and verify_password(password, shop.hashed_password):
        if not shop.is_active:
            raise HTTPException(status_code=403, detail="This shop account has been deactivated")
        set_session_principal(request, shop)
        return principal_out(shop)

    raise HTTPException(status_code=401, detail="Invalid phone/email or password")


@router.post("/logout")
def logout(request: Request):
    request.session.clear()
    return {"ok": True}
