from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, SecretStr
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.database import get_db
from app.core.security import create_access_token, verify_password
from app.models.models import User
from app.services.accounts import lock_account

# There is no sign-up endpoint on purpose: accounts are created with app.cli by whoever
# runs the server, so a stranger who finds it cannot spend that person's API quota.
router = APIRouter(prefix="/auth", tags=["auth"])


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105


class DeleteAccountRequest(BaseModel):
    password: SecretStr


@router.post("/login", response_model=TokenResponse)
def login(form: OAuth2PasswordRequestForm = Depends(), db: Session = Depends(get_db)):
    # PostgreSQL rejects NUL even in a comparison.
    username = form.username.replace("\x00", "").strip().lower()
    user = db.query(User).filter(User.username == username).first()
    if not verify_password(form.password, user.hashed_password if user else None):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return TokenResponse(access_token=create_access_token(user.token_id))


@router.post("/delete-account", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(
    payload: DeleteAccountRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete the account with every note and chunk it owns. This cannot be undone."""
    if not verify_password(payload.password.get_secret_value(), current_user.hashed_password):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Wrong password")
    lock_account(db, current_user.id)  # an upload that is finishing waits, and then gets a 401
    db.delete(current_user)
    db.commit()
