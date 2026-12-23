from sqlalchemy import update
from sqlalchemy.orm import Session

from app.models.models import User


def lock_account(db: Session, user_id: int) -> bool:
    """Hold the user's row until the transaction ends. False if the account is gone.

    The update changes nothing. It is there because SQLite has no SELECT ... FOR UPDATE.
    """
    lock = update(User).where(User.id == user_id).values(token_id=User.token_id)
    return db.execute(lock).rowcount == 1
