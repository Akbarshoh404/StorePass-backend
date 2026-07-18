from fastapi import APIRouter, Depends, Form, HTTPException
from sqlalchemy.orm import Session

from database import get_db
from security import Principal, hash_password, require_principal
from serializers import principal_out

router = APIRouter(prefix="/users", tags=["users"])


@router.get("/me")
def read_me(principal: Principal = Depends(require_principal)):
    return principal_out(principal)


@router.put("/me")
def update_me(
    name: str = Form(None),
    password: str = Form(None),
    principal: Principal = Depends(require_principal),
    db: Session = Depends(get_db),
):
    if name is not None:
        name = name.strip()
        if not name:
            raise HTTPException(status_code=400, detail="Name cannot be empty")
        principal.name = name
    if password:
        if len(password) < 6:
            raise HTTPException(status_code=400, detail="Password must be at least 6 characters")
        principal.hashed_password = hash_password(password)
    db.commit()
    db.refresh(principal)
    return principal_out(principal)
