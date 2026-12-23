from datetime import UTC, datetime, timedelta
from functools import lru_cache

import bcrypt
import jwt

from app.core.config import settings

JWT_ALGORITHM = "HS256"
MIN_PASSWORD_CHARS = 12
MAX_PASSWORD_BYTES = 72  # bcrypt cannot hash more than this


def check_new_password(password: str) -> None:
    if len(password) < MIN_PASSWORD_CHARS:
        raise ValueError(f"The password needs at least {MIN_PASSWORD_CHARS} characters.")
    if len(password.encode()) > MAX_PASSWORD_BYTES:
        raise ValueError(f"The password cannot be longer than {MAX_PASSWORD_BYTES} bytes.")


def hash_password(password: str) -> str:
    check_new_password(password)
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt()).decode()


@lru_cache(maxsize=1)
def _dummy_hash() -> str:
    return bcrypt.hashpw(b"no such user", bcrypt.gensalt()).decode()


def verify_password(password: str, hashed_password: str | None) -> bool:
    """Pass None for an unknown user: the same work is done, so timing reveals nothing."""
    encoded = password.encode("utf-8", "surrogatepass")
    too_long = len(encoded) > MAX_PASSWORD_BYTES
    matches = bcrypt.checkpw(
        encoded[:MAX_PASSWORD_BYTES], (hashed_password or _dummy_hash()).encode()
    )
    return matches and hashed_password is not None and not too_long


def create_access_token(token_id: str) -> str:
    expire = datetime.now(UTC) + timedelta(minutes=settings.access_token_expire_minutes)
    return jwt.encode(
        {"sub": token_id, "exp": expire},
        settings.jwt_secret.get_secret_value(),
        algorithm=JWT_ALGORITHM,
    )


def decode_access_token(token: str) -> str | None:
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[JWT_ALGORITHM],
            options={"require": ["sub", "exp"]},
        )
    except jwt.PyJWTError:
        return None
    return payload["sub"]
