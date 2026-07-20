import secrets
from typing import Optional, Union

from fastapi import Depends, HTTPException, Request
from passlib.context import CryptContext
from sqlalchemy.orm import Session

import models
from database import get_db

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# A logged-in identity is either a User (admin/customer) or a Shop — shops have
# their own contact/password rather than being a User row, since a shop is a
# business account created by the admin, not a person who self-registers.
Principal = Union[models.User, models.Shop]


def hash_password(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain: str, hashed: str) -> bool:
    return pwd_context.verify(plain, hashed)


def generate_qr_token() -> str:
    return secrets.token_urlsafe(16)


def principal_role(principal: Principal) -> str:
    if isinstance(principal, models.Shop):
        return "shop"
    return principal.role.value


def set_session_principal(request: Request, principal: Principal) -> None:
    # Sessions here are a signed cookie, not a server-side store, so there's no
    # session ID to rotate — the equivalent protection is wiping any prior
    # session content at the login boundary, closing session-fixation (an
    # attacker who planted a session cookie before login can't inherit it).
    request.session.clear()
    kind = "shop" if isinstance(principal, models.Shop) else "user"
    request.session["principal"] = {"kind": kind, "id": principal.id}


def get_current_principal(request: Request, db: Session = Depends(get_db)) -> Optional[Principal]:
    session_data = request.session.get("principal")
    if not session_data:
        return None
    kind = session_data.get("kind")
    principal_id = session_data.get("id")
    if kind == "shop":
        return db.query(models.Shop).filter(models.Shop.id == principal_id).first()
    if kind == "user":
        return db.query(models.User).filter(models.User.id == principal_id).first()
    return None


def require_principal(request: Request, db: Session = Depends(get_db)) -> Principal:
    principal = get_current_principal(request, db)
    if not principal:
        raise HTTPException(status_code=401, detail="Not authenticated")
    # A session cookie outlives a suspend action — check is_active on every
    # request (not just at login) so deactivating an account takes effect
    # immediately instead of waiting for the session to expire on its own.
    if not principal.is_active:
        request.session.clear()
        raise HTTPException(status_code=403, detail="This account has been suspended")
    return principal


def require_role(role: str):
    """role is one of 'admin' / 'customer' / 'shop'."""

    def dependency(principal: Principal = Depends(require_principal)) -> Principal:
        if principal_role(principal) != role:
            raise HTTPException(status_code=403, detail="Forbidden for this role")
        return principal

    return dependency
