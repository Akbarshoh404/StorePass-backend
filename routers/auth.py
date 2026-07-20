import datetime
import secrets

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from sqlalchemy.orm import Session

import models
from database import get_db
from google_auth import verify_google_id_token
from rate_limit import limiter
from security import hash_password, set_session_principal, verify_password
from serializers import principal_out

router = APIRouter(prefix="/auth", tags=["auth"])

RESET_TOKEN_TTL = datetime.timedelta(minutes=30)


def _find_principal_by_contact(db: Session, contact: str):
    """Returns (kind, principal) — mirrors the User-then-Shop lookup order used by login."""
    user = db.query(models.User).filter(models.User.contact == contact).first()
    if user:
        return "user", user
    shop = db.query(models.Shop).filter(models.Shop.contact == contact).first()
    if shop:
        return "shop", shop
    return None, None


@router.post("/register")
@limiter.limit("10/minute")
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
@limiter.limit("5/minute")
def login(
    request: Request,
    contact: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    user = db.query(models.User).filter(models.User.contact == contact).first()
    if user and verify_password(password, user.hashed_password):
        if not user.is_active:
            raise HTTPException(status_code=403, detail="This account has been suspended")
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


@router.post("/google")
@limiter.limit("10/minute")
def google_login(request: Request, id_token: str = Form(...), db: Session = Depends(get_db)):
    """"Sign in / sign up with Google" — verifies the Firebase ID token the
    client got from signInWithPopup, then finds-or-creates a customer User by
    email and logs in with the same session cookie as password login. Shops
    are admin-provisioned, not self-service, so a Google account matching an
    existing shop's contact is rejected rather than silently logged in."""
    try:
        claims = verify_google_id_token(id_token)
    except ValueError:
        raise HTTPException(status_code=401, detail="Invalid Google sign-in token")

    email = claims.get("email")
    if not email:
        raise HTTPException(status_code=400, detail="That Google account has no email on file")

    existing_shop = db.query(models.Shop).filter(models.Shop.contact == email).first()
    if existing_shop:
        raise HTTPException(
            status_code=400, detail="This email belongs to a shop account — sign in with its password instead"
        )

    user = db.query(models.User).filter(models.User.contact == email).first()
    if not user:
        user = models.User(
            name=claims.get("name") or email.split("@")[0],
            contact=email,
            # Random, never-shared password — this account only ever signs in
            # via Google. has_password=False surfaces "add a password" in the
            # UI so this account can also sign in without Google if needed.
            hashed_password=hash_password(secrets.token_urlsafe(32)),
            has_password=False,
            role=models.UserRole.customer,
        )
        db.add(user)
        db.commit()
        db.refresh(user)
    elif not user.is_active:
        raise HTTPException(status_code=403, detail="This account has been suspended")

    set_session_principal(request, user)
    return principal_out(user)


@router.post("/forgot-password")
@limiter.limit("5/minute")
def forgot_password(request: Request, contact: str = Form(...), db: Session = Depends(get_db)):
    """Always returns the same generic response regardless of whether the contact
    matches an account — a differing response would let callers enumerate which
    phone numbers/emails are registered."""
    kind, principal = _find_principal_by_contact(db, contact)
    if principal is not None:
        # Invalidate any earlier unused tokens for this principal before issuing a new one.
        db.query(models.PasswordResetToken).filter(
            models.PasswordResetToken.kind == kind,
            models.PasswordResetToken.principal_id == principal.id,
            models.PasswordResetToken.used.is_(False),
        ).update({"used": True})

        token = secrets.token_urlsafe(32)
        db.add(
            models.PasswordResetToken(
                kind=kind,
                principal_id=principal.id,
                token=token,
                expires_at=datetime.datetime.utcnow() + RESET_TOKEN_TTL,
            )
        )
        db.commit()

        # Demo-only: no email/SMS provider is configured, so the reset token is
        # printed to the console — same pattern as the seeded demo credentials.
        print(
            f"\n[password reset] {contact} -> token={token} "
            f"(expires in {int(RESET_TOKEN_TTL.total_seconds() // 60)} min)\n",
            flush=True,
        )

    return {"ok": True, "message": "If an account exists for that contact, a reset code has been issued."}


@router.post("/reset-password")
@limiter.limit("10/minute")
def reset_password(request: Request, token: str = Form(...), password: str = Form(...), db: Session = Depends(get_db)):
    if len(password) < 6:
        raise HTTPException(status_code=400, detail="Password must be at least 6 characters")

    reset = db.query(models.PasswordResetToken).filter(models.PasswordResetToken.token == token).first()
    if not reset or reset.used or reset.expires_at < datetime.datetime.utcnow():
        raise HTTPException(status_code=400, detail="This reset code is invalid or has expired")

    if reset.kind == "shop":
        principal = db.query(models.Shop).filter(models.Shop.id == reset.principal_id).first()
    else:
        principal = db.query(models.User).filter(models.User.id == reset.principal_id).first()
    if not principal:
        raise HTTPException(status_code=400, detail="This reset code is invalid or has expired")

    principal.hashed_password = hash_password(password)
    principal.has_password = True
    reset.used = True
    db.commit()

    return {"ok": True}
