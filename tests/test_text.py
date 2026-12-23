import pytest

from app.services.text_extraction import extract_text, split_pieces, split_text
from tests.conftest import make_pdf, pdf_text


def test_short_paragraphs_share_a_chunk():
    assert split_text("one\n\ntwo\n \nthree", 100, 10) == ["one\n\ntwo\n\nthree"]


def test_paragraphs_are_not_cut_when_they_fit_alone():
    first, second = "a" * 60, "b" * 60
    assert split_text(f"{first}\n\n{second}", 100, 10) == [first, second]


def test_text_of_exactly_one_chunk_gives_one_chunk():
    assert split_text("a" * 100, 100, 10) == ["a" * 100]


@pytest.mark.parametrize(
    "text",
    [
        " ".join(f"word{i}" for i in range(500)),
        " ".join(f"Sentence number {i} ends here." for i in range(100)),
        "".join(chr(0x4E00 + i) for i in range(1001)),
        "".join(f"这是第{i}个句子。" for i in range(100)),
    ],
    ids=["words", "sentences", "unbroken", "chinese"],
)
@pytest.mark.parametrize("overlap", [0, 10, 50])
def test_long_text_is_covered_without_redundant_chunks(text, overlap):
    chunks = split_text(text, 100, overlap)
    assert all(0 < len(chunk) <= 100 for chunk in chunks)
    assert all(b not in a for a, b in zip(chunks, chunks[1:], strict=False))
    # Every chunk is a real slice of the text and there is no gap between two of them.
    covered = 0
    for chunk in chunks:
        at = text.find(chunk, max(0, covered - overlap - 1))
        assert at != -1 and at <= covered + 1
        covered = at + len(chunk)
    assert covered == len(text)


def test_long_text_is_cut_at_sentences():
    chunks = split_text("This is one sentence. " * 20, 100, 0)
    assert all(chunk.endswith(".") for chunk in chunks)


def test_chunks_keep_their_pdf_page():
    pages = extract_text("a.PDF", make_pdf(pdf_text("first page"), b"", pdf_text("third page")))
    pieces = split_pieces(pages, 100, 10)
    assert [(piece.page, piece.text) for piece in pieces] == [(1, "first page"), (3, "third page")]
