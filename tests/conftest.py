import os

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool

from app.cli import create_user
from app.core.config import Settings, settings
from app.core.database import Base, get_db
from app.main import app
from app.services import llm

PASSWORD = "correct horse battery"


@pytest.fixture(autouse=True)
def isolated_settings(monkeypatch):
    """A developer's .env must never reach a test, and no test may reach the network."""
    monkeypatch.setattr(settings, "jwt_secret", SecretStr("t" * 32))
    monkeypatch.setattr(settings, "gemini_api_key", SecretStr("test-key"))
    for name, field in Settings.model_fields.items():
        if name not in {"jwt_secret", "gemini_api_key"}:
            monkeypatch.setattr(settings, name, field.default)

    def no_network(*_args, **_kwargs):
        raise AssertionError("a test tried to reach the network")

    monkeypatch.setattr(httpx, "post", no_network)


@pytest.fixture()
def session_factory(tmp_path):
    """A SQLite file, or the PostgreSQL named by TEST_DATABASE_URL (it is wiped)."""
    # A file rather than memory, so that sessions really are separate connections.
    url = os.environ.get("TEST_DATABASE_URL") or f"sqlite:///{tmp_path / 'test.db'}"
    engine = create_engine(url, poolclass=NullPool)
    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield sessionmaker(autoflush=False, bind=engine)
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture()
def db(session_factory):
    with session_factory() as session:
        yield session


@pytest.fixture()
def client(session_factory):
    def override_get_db():
        with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    # Unexpected exceptions become a 500, as they would in production.
    yield TestClient(app, raise_server_exceptions=False)
    app.dependency_overrides.clear()


@pytest.fixture()
def sign_in(client, db):
    """Create an account and return its request headers."""

    def _sign_in(username: str, password: str = PASSWORD) -> dict[str, str]:
        create_user(db, username, password)
        return login(client, username, password)

    return _sign_in


def login(client: TestClient, username: str, password: str = PASSWORD) -> dict[str, str]:
    response = client.post("/auth/login", data={"username": username, "password": password})
    assert response.status_code == 200, response.text
    return {"Authorization": f"Bearer {response.json()['access_token']}"}


@pytest.fixture()
def ana(sign_in):
    return sign_in("ana")


def upload(client, headers, content=b"Mitosis splits one cell.", filename="a.txt", title="Cells"):
    return client.post(
        "/notes", headers=headers, data={"title": title}, files={"file": (filename, content)}
    )


def ask(client, headers, question="Explain mitosis"):
    return client.post("/query", headers=headers, json={"question": question})


def axis(index: int) -> list[float]:
    vector = [0.0] * llm.EMBEDDING_DIMENSIONS
    vector[index] = 1.0
    return vector


def topic_vector(text: str) -> list[float]:
    """Orthogonal directions, so the expected ranking is exact rather than fuzzy."""
    lowered = text.lower()
    return axis(0 if "mitosis" in lowered else 1 if "photosynthesis" in lowered else 2)


class FakeProvider:
    def __init__(self):
        self.calls: list[str] = []
        self.passages: list[llm.Passage] = []
        self.draft = llm.Draft(True, "It splits a cell [1].", [1])

    def embed_query(self, question):
        self.calls.append("embed_query")
        return topic_vector(question)

    def embed_documents(self, title, texts, *, wait_for_quota=False):
        self.calls.append("embed_documents")
        return [topic_vector(text) for text in texts]

    def generate(self, question, passages):
        self.calls.append("generate")
        self.passages = passages
        return self.draft


@pytest.fixture()
def provider(monkeypatch):
    fake = FakeProvider()
    for name in ("embed_query", "embed_documents", "generate"):
        monkeypatch.setattr(llm, name, getattr(fake, name))
    return fake


def make_pdf(*page_streams: bytes) -> bytes:
    """A minimal PDF whose pages have exactly these content streams."""
    count = len(page_streams)
    kids = " ".join(f"{4 + 2 * i} 0 R" for i in range(count))
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {count} >>".encode(),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    ]
    for i, stream in enumerate(page_streams):
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * i} 0 R >>".encode()
        )
        objects.append(b"<< /Length %d >>\nstream\n%s\nendstream" % (len(stream), stream))
    out = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n%s\nendobj\n" % (number, body)
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\n" % (len(objects) + 1)
    return out + b"startxref\n%d\n%%%%EOF\n" % xref


def pdf_text(text: str) -> bytes:
    return b"BT /F1 12 Tf 72 720 Td (%s) Tj ET" % text.encode("latin-1")
