from datetime import UTC, datetime, timedelta

import jwt
import pytest

from app import cli
from app.core.config import settings
from app.models.models import Chunk, Note, User
from tests.conftest import PASSWORD, login, upload


def bearer(claims: dict, key: str | None = None, algorithm: str = "HS256") -> dict[str, str]:
    secret = settings.jwt_secret.get_secret_value() if key is None else key
    return {"Authorization": f"Bearer {jwt.encode(claims, secret, algorithm=algorithm)}"}


def test_there_is_no_sign_up_endpoint(client):
    response = client.post("/auth/register", json={"email": "a@b.co", "password": PASSWORD})
    assert response.status_code == 404


def test_login_uses_the_form_that_the_docs_page_sends(client, ana):
    assert client.get("/notes", headers=ana).status_code == 200


def test_usernames_ignore_case(client, db, ana):
    assert login(client, " ANA ")
    with pytest.raises(cli.CommandError, match="already exists"):
        cli.create_user(db, "Ana", PASSWORD)


@pytest.mark.parametrize(
    ("username", "password"),
    [("ana", "wrong"), ("nobody", PASSWORD), ("ana", "x" * 100), ("ana\x00b", PASSWORD)],
)
def test_failed_logins_look_the_same(client, ana, username, password):
    response = client.post("/auth/login", data={"username": username, "password": password})
    assert response.status_code == 401
    assert response.json() == {"detail": "Invalid credentials"}


def test_a_long_password_that_shares_the_first_72_bytes_is_rejected(client, db):
    cli.create_user(db, "leo", "p" * 72)
    login(client, "leo", "p" * 72)
    response = client.post("/auth/login", data={"username": "leo", "password": "p" * 73})
    assert response.status_code == 401


@pytest.mark.parametrize("password", ["short", "x" * 73, "ñ" * 37])
def test_new_passwords_have_limits(db, password):
    with pytest.raises(cli.CommandError, match="password"):
        cli.create_user(db, "leo", password)


@pytest.mark.parametrize("username", ["ab", "a" * 33, "with space", "ana@example.org", "ñandu"])
def test_usernames_have_a_plain_format(db, username):
    with pytest.raises(cli.CommandError, match="Usernames"):
        cli.create_user(db, username, PASSWORD)


def test_the_token_does_not_identify_the_person(ana):
    claims = jwt.decode(
        ana["Authorization"].removeprefix("Bearer "), options={"verify_signature": False}
    )
    assert set(claims) == {"sub", "exp"}
    assert "ana" != claims["sub"]


def test_forged_and_incomplete_tokens_are_rejected(client, db, ana):
    subject = db.query(User).one().token_id
    later = datetime.now(UTC) + timedelta(hours=1)
    earlier = datetime.now(UTC) - timedelta(hours=1)
    assert client.get("/notes", headers=bearer({"sub": subject, "exp": later})).status_code == 200

    rejected = [
        bearer({"sub": subject, "exp": later}, key="change-me-in-production"),
        bearer({"sub": subject, "exp": later}, key="", algorithm="none"),
        bearer({"sub": subject, "exp": earlier}),
        bearer({"sub": subject}),
        bearer({"exp": later}),
        bearer({"sub": "1", "exp": later}),
        {"Authorization": "Bearer nonsense"},
        {},
    ]
    assert [client.get("/notes", headers=h).status_code for h in rejected] == [401] * len(rejected)


def test_resetting_a_password_closes_open_sessions(client, db, ana):
    cli.reset_password(db, "ana", "another good password")
    assert client.get("/notes", headers=ana).status_code == 401
    assert login(client, "ana", "another good password")


def test_a_recreated_username_does_not_accept_the_old_token(client, sign_in, ana):
    client.post("/auth/delete-account", headers=ana, json={"password": PASSWORD})
    sign_in("ana")
    assert client.get("/notes", headers=ana).status_code == 401


def test_deleting_an_account_removes_all_of_it_and_nothing_else(client, db, provider, sign_in, ana):
    leo = sign_in("leo")
    upload(client, ana)
    upload(client, leo)

    wrong = client.post("/auth/delete-account", headers=ana, json={"password": "wrong"})
    assert wrong.status_code == 403
    assert db.query(User).count() == 2

    right = client.post("/auth/delete-account", headers=ana, json={"password": PASSWORD})
    assert right.status_code == 204
    assert (db.query(User).count(), db.query(Note).count(), db.query(Chunk).count()) == (1, 1, 1)
    assert len(client.get("/notes", headers=leo).json()) == 1


def test_a_password_with_half_a_character_is_just_wrong(client, ana):
    body = '{"password": "a\\ud800"}'
    response = client.post(
        "/auth/delete-account", headers={**ana, "Content-Type": "application/json"}, content=body
    )
    assert response.status_code == 403


def test_a_rejected_password_is_not_echoed_back(client, ana):
    response = client.post("/auth/delete-account", headers=ana, json={"password": ["sentinel"]})
    assert response.status_code == 422
    assert "sentinel" not in response.text
