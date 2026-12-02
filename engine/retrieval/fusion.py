"""Rank fusion and context selection."""
from __future__ import annotations

from collections.abc import Hashable, Sequence


def reciprocal_rank_fusion(rankings: Sequence[Sequence[Hashable]], k: int = 60,
                           weights: Sequence[float] | None = None) -> list[tuple[Hashable, float]]:
    """RRF (Cormack et al. 2009): score(d) = sum_i w_i / (k + rank_i(d)).

    Chosen over score normalisation because cosine similarity, BM25 and exact-match scores live on
    incomparable scales; RRF only uses ranks, needs no tuning per corpus, and is robust when one retriever
    returns nothing (e.g. lexical-only degradation when embeddings are unavailable).
    """
    weights = weights or [1.0] * len(rankings)
    scores: dict[Hashable, float] = {}
    for ranking, w in zip(rankings, weights, strict=True):
        for rank, doc in enumerate(ranking, 1):
            scores[doc] = scores.get(doc, 0.0) + w / (k + rank)
    return sorted(scores.items(), key=lambda kv: -kv[1])


def select_context(ranked: list[dict], top_k: int, max_chars: int, max_per_file: int) -> list[dict]:
    """Greedy selection in rank order under a chunk count, character budget and per-file cap.

    Chunks whose line range is contained in an already-selected chunk of the same file are skipped
    (overlapping windows would waste the budget on duplicate code).
    """
    chosen: list[dict] = []
    per_file: dict[str, int] = {}
    used = 0
    for c in ranked:
        if len(chosen) >= top_k:
            break
        fp = c["file_path"]
        if per_file.get(fp, 0) >= max_per_file:
            continue
        if any(o["file_path"] == fp and o["start_line"] <= c["start_line"] and c["end_line"] <= o["end_line"]
               for o in chosen):
            continue
        size = len(c.get("raw_code_content", ""))
        if chosen and used + size > max_chars:
            continue
        chosen.append(c)
        per_file[fp] = per_file.get(fp, 0) + 1
        used += size
    return chosen
