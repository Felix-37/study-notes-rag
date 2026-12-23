"""Administration commands: python -m app.cli --help"""

import argparse
import getpass
import re
import sys

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import SessionLocal
from app.core.security import hash_password
from app.models.models import Chunk, User, new_token_id
from app.services.llm import ProviderError
from app.services.rag import reindex

USERNAME = re.compile(r"[a-z0-9_-]{3,32}")


class CommandError(Exception):
    """Shown to the person at the terminal without a traceback."""


def create_user(db: Session, username: str, password: str) -> None:
    username = username.strip().lower()
    if not USERNAME.fullmatch(username):
        raise CommandError("Usernames have 3 to 32 letters (a-z), digits, '-' or '_'.")
    db.add(User(username=username, hashed_password=_hash(password)))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise CommandError(f"The user '{username}' already exists.") from None


def reset_password(db: Session, username: str, password: str) -> None:
    user = db.scalar(select(User).where(User.username == username.strip().lower()))
    if user is None:
        raise CommandError("There is no such user.")
    user.hashed_password = _hash(password)
    user.token_id = new_token_id()  # signs out every open session
    db.commit()


def _hash(password: str) -> str:
    try:
        return hash_password(password)
    except ValueError as exc:
        raise CommandError(str(exc)) from None


def _ask_password() -> str:
    # Never an argument: arguments stay in the shell history and the process list.
    password = getpass.getpass("Password: ")
    if password != getpass.getpass("Repeat it: "):
        raise CommandError("The passwords do not match.")
    return password


def _reindex(db: Session, confirmed: bool) -> None:
    target = settings.embedding_model_id
    total = db.scalar(select(func.count(Chunk.id)).where(Chunk.embedding_model != target))
    print(f"This sends {total} stored chunks, from every user, to {target}.")
    if not confirmed and input("Continue? [y/N] ").strip().lower() != "y":
        raise CommandError("Cancelled.")
    print(f"Reindexed {reindex(db)} chunks.")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    for name, text in (
        ("create-user", "create an account"),
        ("reset-password", "change a password and close every session"),
    ):
        commands.add_parser(name, help=text).add_argument("username")
    commands.add_parser(
        "reindex", help="embed all notes again after changing provider or model"
    ).add_argument("--yes", action="store_true", help="do not ask for confirmation")
    args = parser.parse_args(argv)

    try:
        with SessionLocal() as db:
            if args.command == "create-user":
                create_user(db, args.username, _ask_password())
                print("User created.")
            elif args.command == "reset-password":
                reset_password(db, args.username, _ask_password())
                print("Password changed.")
            else:
                _reindex(db, args.yes)
    except CommandError as exc:
        print(exc, file=sys.stderr)
        return 1
    except ProviderError as exc:
        print(exc.public_detail, file=sys.stderr)
        if args.command == "reindex":
            print("Finished notes are saved. Run it again to continue.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
