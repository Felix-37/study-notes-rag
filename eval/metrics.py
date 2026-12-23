import re


def contains(text: str, evidence: str) -> bool:
    """Compare ignoring line breaks, which PDF extraction puts in the middle of a sentence."""
    return re.sub(r"\s+", " ", evidence) in re.sub(r"\s+", " ", text)


def rank_of(evidence: str, texts: list[str]) -> int | None:
    """Position, from 1, of the first text that contains the evidence."""
    return next((i for i, text in enumerate(texts, 1) if contains(text, evidence)), None)


def recall(ranks: list[int | None]) -> float:
    return sum(rank is not None for rank in ranks) / len(ranks)


def mean_reciprocal_rank(ranks: list[int | None]) -> float:
    return sum(1 / rank for rank in ranks if rank) / len(ranks)
