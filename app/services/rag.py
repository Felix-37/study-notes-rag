import heapq
import math
import struct
from dataclasses import dataclass
from typing import Literal

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models.models import Chunk, Note
from app.services import llm
from app.services.accounts import lock_account
from app.services.text_extraction import extract_text, split_pieces


class EmptyNoteError(Exception):
    """The file has no extractable text (it is empty, or a scanned PDF)."""


class StorageLimitError(Exception):
    """Storing this note would exceed the user's chunk limit."""


class AccountDeletedError(Exception):
    """The account was deleted while its note was being processed."""


class ReindexRequiredError(Exception):
    """Some stored vectors come from a model other than the configured one."""


@dataclass(frozen=True)
class Source:
    number: int
    note_id: int
    title: str
    page: int | None
    excerpt: str


@dataclass(frozen=True)
class Answer:
    status: Literal["answered", "not_found", "no_notes"]
    answer: str | None
    sources: list[Source]


def pack_vector(vector: list[float]) -> bytes:
    return struct.pack(f"<{len(vector)}f", *vector)


def unpack_vector(raw: bytes) -> tuple[float, ...]:
    return struct.unpack(f"<{len(raw) // 4}f", raw)


def ingest_note(db: Session, owner_id: int, title: str, filename: str, raw_bytes: bytes) -> Note:
    db.rollback()  # reading a PDF can take a while: give the connection back meanwhile
    pieces = split_pieces(
        extract_text(filename, raw_bytes), settings.chunk_size, settings.chunk_overlap
    )
    if not pieces:
        raise EmptyNoteError
    _check_storage(db, owner_id, len(pieces))
    db.rollback()  # the provider can take minutes

    vectors = llm.embed_documents(title, [piece.text for piece in pieces])

    # The account or its other notes may have changed since. With the lock, the checks hold
    # until the commit.
    if not lock_account(db, owner_id):
        raise AccountDeletedError
    _check_storage(db, owner_id, len(pieces))
    note = Note(owner_id=owner_id, title=title)
    note.chunks = [
        Chunk(
            position=position,
            page=piece.page,
            content=piece.text,
            embedding=pack_vector(vector),
            embedding_model=settings.embedding_model_id,
        )
        for position, (piece, vector) in enumerate(zip(pieces, vectors, strict=True))
    ]
    db.add(note)
    db.commit()
    db.refresh(note)
    return note


def _check_storage(db: Session, owner_id: int, new_chunks: int) -> None:
    stored = db.scalar(select(func.count(Chunk.id)).join(Note).where(Note.owner_id == owner_id))
    if stored + new_chunks > settings.max_chunks_per_user:
        raise StorageLimitError


def find_sources(db: Session, owner_id: int, question: str) -> list[Source]:
    """The user's chunks closest to the question, best first. Empty if there are no notes."""
    # Columns instead of Chunk objects: only the winners need their text loaded.
    rows = db.execute(
        select(Chunk.id, Chunk.embedding, Chunk.embedding_model)
        .join(Note)
        .where(Note.owner_id == owner_id)
    ).all()
    db.rollback()  # do not hold a connection while the provider answers
    if not rows:
        return []
    if any(row.embedding_model != settings.embedding_model_id for row in rows):
        raise ReindexRequiredError

    query = llm.embed_query(question)
    best = heapq.nlargest(
        settings.top_k,
        ((math.sumprod(query, unpack_vector(row.embedding)), row.id) for row in rows),
    )
    best_ids = [chunk_id for _score, chunk_id in best]
    found = {
        row.id: row
        for row in db.execute(
            select(Chunk.id, Chunk.note_id, Chunk.page, Chunk.content, Note.title)
            .join(Note)
            .where(Chunk.id.in_(best_ids), Note.owner_id == owner_id)
        )
    }
    db.rollback()
    # A note deleted by another request in the meantime simply drops out.
    rows = [found[chunk_id] for chunk_id in best_ids if chunk_id in found]
    return [
        Source(number, row.note_id, row.title, row.page, row.content)
        for number, row in enumerate(rows, start=1)
    ]


def answer_question(db: Session, owner_id: int, question: str) -> Answer:
    sources = find_sources(db, owner_id, question)
    if not sources:
        return Answer("no_notes", None, [])

    draft = llm.generate(
        question, [llm.Passage(source.number, source.title, source.excerpt) for source in sources]
    )
    # The excerpts come from the database, so the model cannot invent what a note says.
    cited = [source for source in sources if source.number in draft.citations]
    if not (draft.answerable and draft.answer and cited):
        return Answer("not_found", None, [])
    return Answer("answered", draft.answer, cited)


def reindex(db: Session) -> int:
    """Embed again every chunk that comes from another model.

    Each note is saved as soon as it is done, so after a failure the next run continues
    where this one stopped. Notes deleted in the meantime are skipped.
    """
    model = settings.embedding_model_id
    pending = select(Chunk.note_id).where(Chunk.embedding_model != model).distinct()
    updated = 0
    for note_id in db.scalars(pending).all():
        chunks = db.execute(
            select(Chunk.id, Chunk.content, Note.title).join(Note).where(Note.id == note_id)
        ).all()
        db.rollback()
        if not chunks:
            continue
        texts = [chunk.content for chunk in chunks]
        vectors = llm.embed_documents(chunks[0].title, texts, wait_for_quota=True)
        for chunk, vector in zip(chunks, vectors, strict=True):
            updated += db.execute(
                update(Chunk)
                .where(Chunk.id == chunk.id)
                .values(embedding=pack_vector(vector), embedding_model=model)
            ).rowcount
        db.commit()
    return updated
