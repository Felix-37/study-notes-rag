import pytest

from app import cli
from app.core.config import settings
from app.models.models import Chunk
from app.services import llm
from app.services.rag import reindex
from tests.conftest import ask, axis, make_pdf, pdf_text, upload


def test_an_answer_cites_the_stored_text(client, ana, provider):
    upload(client, ana, b"Photosynthesis turns light into sugar.", title="Plants")
    pdf = make_pdf(pdf_text("Cover"), pdf_text("Mitosis splits one cell."))
    note_id = upload(client, ana, pdf, "cells.pdf", "Cells").json()["id"]

    response = ask(client, ana)

    assert response.status_code == 200
    assert response.json() == {
        "status": "answered",
        "answer": "It splits a cell [1].",
        "sources": [
            {
                "number": 1,
                "note_id": note_id,
                "title": "Cells",
                "page": 2,
                "excerpt": "Mitosis splits one cell.",
            }
        ],
    }


def test_only_the_top_k_passages_are_sent(client, ana, provider, monkeypatch):
    monkeypatch.setattr(settings, "top_k", 2)
    for _ in range(4):
        upload(client, ana)
    ask(client, ana)
    assert [passage.number for passage in provider.passages] == [1, 2]


def test_without_notes_the_provider_is_not_called(client, ana, provider):
    assert ask(client, ana).json() == {"status": "no_notes", "answer": None, "sources": []}
    assert provider.calls == []


def test_another_users_text_never_reaches_the_provider(client, ana, sign_in, provider):
    upload(client, ana, b"Mitosis is a private topic.", title="Private")
    leo = sign_in("leo")
    upload(client, leo, b"Something else.", title="Mine")

    ask(client, leo)

    assert [(passage.title, passage.text) for passage in provider.passages] == [
        ("Mine", "Something else.")
    ]


def test_invented_and_repeated_citations_are_dropped(client, ana, provider):
    upload(client, ana)
    provider.draft = llm.Draft(True, "Yes [1].", [1, 1, 99, 0, -1])
    assert [source["number"] for source in ask(client, ana).json()["sources"]] == [1]


@pytest.mark.parametrize(
    "draft",
    [
        llm.Draft(False, "A guess [1].", [1]),
        llm.Draft(True, "No source.", []),
        llm.Draft(True, "Invented source [9].", [9]),
        llm.Draft(True, "", [1]),
    ],
)
def test_an_answer_without_support_is_not_returned(client, ana, provider, draft):
    upload(client, ana)
    provider.draft = draft
    assert ask(client, ana).json() == {"status": "not_found", "answer": None, "sources": []}


@pytest.mark.parametrize("question", ["", "   ", "q" * 2001])
def test_bad_questions_are_rejected(client, ana, provider, question):
    assert ask(client, ana, question).status_code == 422
    assert provider.calls == []


def test_changing_the_model_requires_a_reindex(client, db, ana, provider, monkeypatch):
    upload(client, ana)
    upload(client, ana)
    monkeypatch.setattr(settings, "llm_provider", "ollama")
    provider.calls.clear()
    assert ask(client, ana).status_code == 409
    assert provider.calls == []

    calls = 0

    def fail_on_the_second_note(_title, texts, **_options):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise llm.ProviderError("embeddings: HTTP 500")
        return [axis(0) for _ in texts]

    with monkeypatch.context() as patch:
        patch.setattr(llm, "embed_documents", fail_on_the_second_note)
        with pytest.raises(llm.ProviderError):
            reindex(db)
    assert ask(client, ana).status_code == 409

    # The first note was saved, so only the second one is sent again.
    assert reindex(db) == 1
    assert ask(client, ana).json()["status"] == "answered"


def test_reindex_asks_before_sending_notes(client, db, ana, provider, monkeypatch, capsys):
    upload(client, ana)
    provider.calls.clear()
    monkeypatch.setattr(cli, "SessionLocal", lambda: db)
    monkeypatch.setattr("builtins.input", lambda _prompt: "")
    assert cli.main(["reindex"]) == 1
    assert "gemini/gemini-embedding-2" in capsys.readouterr().out
    assert provider.calls == []


def test_the_excerpt_is_the_whole_cited_passage(client, ana, provider):
    text = "Mitosis. " + "filler " * 100 + "The evidence is at the end."
    upload(client, ana, text.encode())
    assert ask(client, ana).json()["sources"][0]["excerpt"] == text


def test_a_note_replaced_during_the_search_is_not_shown_to_its_old_owner(
    client, ana, sign_in, provider, monkeypatch
):
    note_id = upload(client, ana).json()["id"]
    leo = sign_in("leo")

    def swap_notes_meanwhile(question):
        client.delete(f"/notes/{note_id}", headers=ana)
        upload(client, leo, b"Mitosis, private.", title="Private")
        return axis(0)

    monkeypatch.setattr(llm, "embed_query", swap_notes_meanwhile)
    assert ask(client, ana).json()["status"] == "no_notes"


def test_a_note_deleted_during_a_reindex_is_skipped(client, db, ana, provider, monkeypatch):
    first = upload(client, ana).json()["id"]
    upload(client, ana)
    monkeypatch.setattr(settings, "llm_provider", "ollama")

    def delete_meanwhile(_title, texts, **_options):
        client.delete(f"/notes/{first}", headers=ana)
        return [axis(0) for _ in texts]

    monkeypatch.setattr(llm, "embed_documents", delete_meanwhile)
    assert reindex(db) == 1
    assert {model for (model,) in db.query(Chunk.embedding_model)} == {"ollama/embeddinggemma"}
