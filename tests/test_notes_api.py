import io
import subprocess
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from pypdf import PdfReader, PdfWriter
from sqlalchemy import event, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import StatementError
from sqlalchemy.pool import Pool

from app.core.config import settings
from app.core.database import engine
from app.models.models import Chunk
from app.services import text_extraction
from app.services.llm import ProviderError
from app.services.text_extraction import FileTooComplexError, Piece, _storable, extract_text
from tests.conftest import PASSWORD, ask, axis, login, make_pdf, pdf_text, upload


def encrypted_pdf() -> bytes:
    writer = PdfWriter()
    writer.append(PdfReader(io.BytesIO(make_pdf(pdf_text("secret")))))
    writer.encrypt("password", algorithm="RC4-128")
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def test_upload_list_and_delete(client, ana, provider):
    first = upload(client, ana, title="  One  ")
    assert first.status_code == 201, first.text
    assert first.json()["title"] == "One"
    upload(client, ana, title="Two")

    page = client.get("/notes?limit=1&offset=1", headers=ana)
    assert [note["title"] for note in page.json()] == ["Two"]

    assert client.delete(f"/notes/{first.json()['id']}", headers=ana).status_code == 204
    assert [note["title"] for note in client.get("/notes", headers=ana).json()] == ["Two"]


def test_another_users_note_looks_missing(client, ana, sign_in, provider):
    note_id = upload(client, ana).json()["id"]
    leo = sign_in("leo")

    assert client.get("/notes", headers=leo).json() == []
    assert client.delete(f"/notes/{note_id}", headers=leo).status_code == 404
    assert len(client.get("/notes", headers=ana).json()) == 1


@pytest.mark.parametrize("note_id", ["0", "99999999999999999999", "2147483648"])
def test_impossible_ids_are_a_client_error(client, ana, note_id):
    assert client.delete(f"/notes/{note_id}", headers=ana).status_code == 422


@pytest.mark.parametrize(
    ("filename", "content", "status"),
    [
        ("lecture.exe", b"text", 415),
        ("empty.txt", b"  \n ", 422),
        ("empty.pdf", b"", 422),
        ("garbage.pdf", b"this is not a pdf", 422),
        ("truncated.pdf", make_pdf(pdf_text("hello"))[:120], 422),
        ("encrypted.pdf", encrypted_pdf(), 422),
        ("scanned.pdf", make_pdf(b""), 422),
        ("long.pdf", make_pdf(*[b""] * 101), 413),
        ("long.txt", b"a" * 200_001, 413),
        ("big.txt", b"a" * (5 * 1024 * 1024 + 1), 413),
    ],
)
def test_bad_files_are_rejected_before_calling_the_provider(
    client, ana, provider, filename, content, status
):
    response = upload(client, ana, content=content, filename=filename)
    assert response.status_code == status, response.text
    assert provider.calls == []


@pytest.mark.parametrize(
    "stream",
    [
        b"BT /F1 12 Tf " + b"(aaaaaaaaaaaaaaaa) Tj " * 100_000 + b"ET",
        b"BT /F1 12 Tf " + b"[(aaaa) 1 (aaaa)] TJ " * 100_000 + b"ET",
        b"q Q " * 1_000_000,
    ],
    ids=["text", "text-arrays", "drawing"],
)
def test_a_pdf_that_expands_is_stopped(client, ana, provider, monkeypatch, stream):
    monkeypatch.setattr(settings, "max_pdf_seconds", 3.0)
    started = time.monotonic()
    response = upload(client, ana, content=make_pdf(stream), filename="bomb.pdf")
    assert response.status_code in (413, 422)
    # Twice the limit plus slack for slow CI machines.
    assert time.monotonic() - started < 15
    assert provider.calls == []


@pytest.mark.parametrize("title", ["", "   ", "t" * 256, "a\x00b"])
def test_bad_titles_are_rejected(client, ana, provider, title):
    assert upload(client, ana, title=title).status_code == 422
    assert provider.calls == []


@pytest.mark.parametrize("headers", [{}, {"Content-Length": "10"}])
def test_a_huge_body_is_cut_off_without_a_token(client, headers):
    sent = 0

    def body():
        nonlocal sent
        for _ in range(40):
            sent += 1024 * 1024
            yield b"x" * (1024 * 1024)

    response = client.post(
        "/notes",
        content=body(),
        headers={"Content-Type": "multipart/form-data; boundary=x", **headers},
    )
    assert response.status_code == 413


def test_a_huge_json_body_is_rejected(client, ana):
    assert ask(client, ana, "x" * 70_000).status_code == 413


@pytest.mark.parametrize(
    "content",
    ["mañana".encode(encoding) for encoding in ("utf-8", "utf-8-sig", "cp1252", "utf-16")]
    + [b"ma\x00\xc3\xb1ana"],
)
def test_text_encodings(client, db, ana, provider, content):
    assert upload(client, ana, content=content).status_code == 201
    assert db.query(Chunk).one().content == "mañana"


def test_a_broken_utf16_file_is_rejected(client, ana, provider):
    assert upload(client, ana, content=b"\xff\xfea").status_code == 422


def test_storage_is_limited_per_user(client, ana, sign_in, provider, monkeypatch):
    monkeypatch.setattr(settings, "max_chunks_per_user", 1)
    leo = sign_in("leo")
    assert upload(client, ana).status_code == 201
    assert upload(client, ana).status_code == 409
    assert upload(client, leo).status_code == 201
    assert provider.calls == ["embed_documents"] * 2


def test_a_failed_upload_leaves_nothing_behind(client, db, ana, provider, monkeypatch):
    def fail(_title, _texts):
        raise ProviderError("batchEmbedContents: HTTP 503")

    monkeypatch.setattr("app.services.llm.embed_documents", fail)
    response = upload(client, ana)
    assert response.status_code == 502
    assert "503" not in response.text
    assert client.get("/notes", headers=ana).json() == []


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_text_hidden_in_a_form_still_counts_towards_the_limit():
    """pypdf swallows exceptions there, which would store the note with text missing."""
    form = b"BT /F1 12 Tf (%s) Tj ET" % (b"a" * 210_000)
    pdf = make_pdf(b"/X Do").replace(b"/Font <<", b"/XObject << /X 6 0 R >> /Font <<")
    form_object = (
        b"6 0 obj\n<< /Type /XObject /Subtype /Form /BBox [0 0 9 9] "
        b"/Resources << /Font << /F1 3 0 R >> >> /Length %d >>\nstream\n%s\nendstream\nendobj\n"
        % (len(form), form)
    )
    with pytest.raises(FileTooComplexError):
        extract_text("form.pdf", pdf.replace(b"xref\n0", form_object + b"xref\n0", 1))


def test_a_pdf_that_is_slow_before_drawing_anything_is_killed(monkeypatch):
    monkeypatch.setattr(settings, "max_pdf_seconds", 1.5)
    with pytest.raises(FileTooComplexError, match="too long"):
        extract_text("slow.pdf", make_pdf(b"1 " * 5_000_000))


def test_the_pdf_process_does_not_receive_secrets(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "sentinel")
    seen = {}

    def spy(_command, **options):
        seen.update(options["env"])
        return subprocess.CompletedProcess([], 0, stdout=b"[]")

    monkeypatch.setattr("app.services.text_extraction.subprocess.run", spy)
    extract_text("a.pdf", b"")
    assert set(seen) <= {"SYSTEMROOT", "LD_LIBRARY_PATH"}


def test_half_characters_are_repaired():
    assert _storable("a\ud835b") == "a\ufffdb"
    assert _storable("\ud835\udc00") == "\U0001d400"


def test_an_upload_does_not_outlive_its_account(client, db, ana, sign_in, provider, monkeypatch):
    def delete_account_meanwhile(_title, texts, **_options):
        client.post("/auth/delete-account", headers=ana, json={"password": PASSWORD})
        sign_in("leo")
        return [axis(0) for _ in texts]

    monkeypatch.setattr("app.services.llm.embed_documents", delete_account_meanwhile)
    assert upload(client, ana).status_code == 401
    assert client.get("/notes", headers=login(client, "leo")).json() == []
    assert db.query(Chunk).count() == 0


def test_parallel_uploads_cannot_exceed_the_limit(client, db, ana, provider, monkeypatch):
    monkeypatch.setattr(settings, "max_chunks_per_user", 2)
    everyone_has_checked = threading.Barrier(5)

    def wait_for_the_others(_title, texts, **_options):
        everyone_has_checked.wait(timeout=20)
        return [axis(0) for _ in texts]

    monkeypatch.setattr("app.services.llm.embed_documents", wait_for_the_others)
    with ThreadPoolExecutor(5) as pool:
        codes = list(pool.map(lambda _: upload(client, ana).status_code, range(5)))
    assert sorted(codes) == [201, 201, 409, 409, 409]
    assert db.query(Chunk).count() == 2


def test_slow_work_does_not_hold_a_connection(client, ana, monkeypatch, provider):
    open_during_call = []

    def look(_title, texts, **_options):
        open_during_call.append(connections.checked_out)
        return [axis(0) for _ in texts]

    class Connections:
        checked_out = 0

    connections = Connections()

    @event.listens_for(Pool, "checkout")
    def out(*_args):
        connections.checked_out += 1

    @event.listens_for(Pool, "checkin")
    def back(*_args):
        connections.checked_out -= 1

    def look_while_reading(_filename, _raw_bytes):
        open_during_call.append(connections.checked_out)
        return [Piece("Mitosis", 1)]

    monkeypatch.setattr("app.services.llm.embed_documents", look)
    monkeypatch.setattr("app.services.rag.extract_text", look_while_reading)
    try:
        assert upload(client, ana).status_code == 201
    finally:
        event.remove(Pool, "checkout", out)
        event.remove(Pool, "checkin", back)
    assert open_during_call == [0, 0]


def test_database_errors_do_not_print_what_was_being_stored():
    with pytest.raises(StatementError) as error, engine.connect() as connection:
        connection.execute(text("SELECT * FROM missing WHERE x = :x"), {"x": "sentinel"})
    assert "sentinel" not in str(error.value)


def test_a_queue_of_pdfs_does_not_wait_forever(client, ana, provider, monkeypatch):
    monkeypatch.setattr(settings, "max_pdf_seconds", 0.1)
    monkeypatch.setattr("app.services.text_extraction._pdf_slots", threading.BoundedSemaphore(1))
    with text_extraction._pdf_slots:
        assert upload(client, ana, pdf_text("Mitosis"), "a.pdf").status_code == 503
        assert upload(client, ana).status_code == 201


def test_a_broken_pdf_process_is_not_blamed_on_the_file(client, ana, monkeypatch, caplog):
    stderr = b"Traceback\nModuleNotFoundError: sentinel"
    failed = subprocess.CompletedProcess([], 1, stdout=b"", stderr=stderr)
    monkeypatch.setattr("app.services.text_extraction.subprocess.run", lambda *_a, **_k: failed)
    assert upload(client, ana, b"", "a.pdf").status_code == 500
    assert "ModuleNotFoundError" in caplog.text
    assert "sentinel" not in caplog.text


def test_an_upload_that_ends_while_the_account_is_deleted(client, db, ana, provider):
    """The deletion has the lock first, so the upload waits for it and finds no account."""
    codes = []
    second = threading.Thread(target=lambda: codes.append(upload(client, ana).status_code))

    @event.listens_for(Engine, "before_cursor_execute")
    def start_upload(_conn, _cursor, statement, *_args):
        if statement.startswith("DELETE FROM users"):
            second.start()
            second.join(timeout=1)

    try:
        deleted = client.post("/auth/delete-account", headers=ana, json={"password": PASSWORD})
    finally:
        event.remove(Engine, "before_cursor_execute", start_upload)
    second.join(timeout=20)
    assert deleted.status_code == 204
    assert codes == [401]
    assert db.query(Chunk).count() == 0
