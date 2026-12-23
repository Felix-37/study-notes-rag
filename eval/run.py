"""Measure retrieval and answers with the configured provider: python -m eval.run

It uses your own key and quota (about 100 small requests) and sends only the made-up
notes in eval/notes. Your database is not touched.
"""

import argparse
import json
import re
import time
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core.config import settings
from app.core.database import Base
from app.models.models import User
from app.services import llm
from app.services.rag import answer_question, find_sources, ingest_note
from eval.metrics import mean_reciprocal_rank, rank_of, recall

HERE = Path(__file__).parent
CHUNKINGS = [(800, 100), (1200, 150)]


def load_notes(size: int, overlap: int) -> tuple[Session, int]:
    settings.chunk_size, settings.chunk_overlap = size, overlap
    engine = create_engine("sqlite://", poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = Session(engine)
    user = User(username="eval", hashed_password="-")
    db.add(user)
    db.commit()
    for path in sorted((HERE / "notes").iterdir()):
        ingest_note(db, user.id, path.stem, path.name, path.read_bytes())
    return db, user.id


def measure_retrieval(db: Session, user_id: int, questions: list[dict]) -> dict:
    ranks = []
    for item in questions:
        sources = find_sources(db, user_id, item["question"])
        ranks.append(rank_of(item["evidence"], [source.excerpt for source in sources]))
    return {
        "chunks": sum(len(note.chunks) for note in db.get(User, user_id).notes),
        f"recall_at_{settings.top_k}": round(recall(ranks), 3),
        f"mrr_at_{settings.top_k}": round(mean_reciprocal_rank(ranks), 3),
    }


def measure_answers(db: Session, user_id: int, questions: list[dict], pause: float) -> dict:
    details = []
    errors: list[str] = []
    for item in questions:
        entry = {"question": item["question"], "expected_note": item["note"]}
        result = None
        for _attempt in range(3):
            try:
                result = answer_question(db, user_id, item["question"])
                break
            except llm.ProviderError as exc:
                errors.append(str(exc))
                time.sleep(4 * pause)
        if result is None:
            details.append({**entry, "status": "error"})
        else:
            entry |= {"status": result.status, "answer": result.answer}
            if item["note"]:
                excerpts = [source.excerpt for source in result.sources]
                entry["cites_evidence"] = rank_of(item["evidence"], excerpts) is not None
                # Without the citations: the 4 in "[4]" is not an answer.
                said = re.sub(r"\[[\d,\s]+\]", "", result.answer or "")
                entry["correct"] = bool(re.search(item["expected"], said, re.I))
            details.append(entry)
        time.sleep(pause)
    in_notes = [d for d in details if d["expected_note"]]
    not_in_notes = [d for d in details if not d["expected_note"]]
    return {
        "in_notes": len(in_notes),
        "answered": sum(d["status"] == "answered" for d in in_notes),
        "answered_correctly": sum(d.get("correct", False) for d in in_notes),
        "answered_citing_the_evidence": sum(d.get("cites_evidence", False) for d in in_notes),
        "not_in_notes": len(not_in_notes),
        "correctly_not_found": sum(d["status"] == "not_found" for d in not_in_notes),
        "without_result": sum(d["status"] == "error" for d in details),
        "provider_errors_retried": errors,
        "details": details,
    }


def main() -> None:
    parser = argparse.ArgumentParser(prog="python -m eval.run", description=__doc__)
    parser.add_argument("--pause", type=float, default=4.5, help="seconds between answers")
    pause = parser.parse_args().pause

    questions = json.loads((HERE / "questions.json").read_text("utf-8"))
    answerable = [item for item in questions if item["note"]]
    results: dict = {
        "embedding_model": settings.embedding_model_id,
        "chat_model": settings.gemini_chat_model
        if settings.llm_provider == "gemini"
        else settings.ollama_chat_model,
        "retrieval": {},
    }
    for size, overlap in CHUNKINGS:
        db, user_id = load_notes(size, overlap)
        measured = measure_retrieval(db, user_id, answerable)
        results["retrieval"][f"{size}/{overlap}"] = measured
        print(f"{size}/{overlap}: {measured}", flush=True)
        if settings.llm_provider == "gemini":
            time.sleep(llm.QUOTA_WINDOW_SECONDS)  # the free tier embeds 100 texts a minute

    # The last chunking is the default one.
    results["answers"] = measure_answers(db, user_id, questions, pause)
    print({key: value for key, value in results["answers"].items() if key != "details"})
    (HERE / "results.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + "\n", "utf-8", newline="\n"
    )


if __name__ == "__main__":
    main()
