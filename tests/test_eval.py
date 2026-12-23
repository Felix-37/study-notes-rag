import json
from pathlib import Path

import pytest

from app.services.text_extraction import extract_text, split_pieces
from eval.metrics import mean_reciprocal_rank, rank_of, recall
from eval.run import CHUNKINGS

EVAL = Path(__file__).parent.parent / "eval"


def test_metrics():
    assert rank_of("two words", ["none", "has two\nwords"]) == 2
    assert rank_of("absent", ["none"]) is None
    assert recall([1, 4, None, 2]) == 0.75
    assert mean_reciprocal_rank([1, 2, None, 4]) == 0.4375


@pytest.mark.parametrize(("size", "overlap"), CHUNKINGS)
def test_every_question_has_its_evidence_whole_in_one_chunk(size, overlap):
    for item in json.loads((EVAL / "questions.json").read_text("utf-8")):
        if item["note"]:
            raw = (EVAL / "notes" / item["note"]).read_bytes()
            pieces = split_pieces(extract_text(item["note"], raw), size, overlap)
            assert rank_of(item["evidence"], [piece.text for piece in pieces]), item
