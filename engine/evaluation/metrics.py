"""Retrieval and answer metrics for the RepoReader evaluation.

Relevance is judged at FILE level so that pipelines with different chunkers (sliding window vs. AST) are
compared fairly: a ranking of chunks is collapsed to the ordered list of unique files it touches.

- expected files: gain 1.0, required for recall
- related files:  gain 0.5, count as relevant for precision but are not required for recall
"""
from __future__ import annotations

import math
import re
from collections.abc import Iterable, Sequence


def unique_files(chunks: Iterable[dict]) -> list[str]:
    seen: list[str] = []
    for c in chunks:
        fp = c["file_path"]
        if fp not in seen:
            seen.append(fp)
    return seen


def recall_at_k(ranked: Sequence[str], expected: Sequence[str], k: int) -> float:
    if not expected:
        return float("nan")
    return len(set(ranked[:k]) & set(expected)) / len(set(expected))


def precision_at_k(ranked: Sequence[str], expected: Sequence[str], related: Sequence[str], k: int) -> float:
    if not expected:
        return float("nan")
    relevant = set(expected) | set(related)
    return len([f for f in ranked[:k] if f in relevant]) / k


def mrr(ranked: Sequence[str], expected: Sequence[str]) -> float:
    if not expected:
        return float("nan")
    for i, f in enumerate(ranked, 1):
        if f in expected:
            return 1.0 / i
    return 0.0


def ndcg_at_k(ranked: Sequence[str], expected: Sequence[str], related: Sequence[str], k: int) -> float:
    if not expected:
        return float("nan")

    def gain(f: str) -> float:
        return 1.0 if f in expected else (0.5 if f in related else 0.0)

    dcg = sum(gain(f) / math.log2(i + 2) for i, f in enumerate(ranked[:k]))
    ideal_gains = sorted([1.0] * len(set(expected)) + [0.5] * len(set(related) - set(expected)), reverse=True)[:k]
    idcg = sum(g / math.log2(i + 2) for i, g in enumerate(ideal_gains))
    return dcg / idcg if idcg else 0.0


def symbol_coverage(context_chunks: Iterable[dict], symbols: Sequence[str]) -> float:
    """Fraction of expected symbols whose identifier appears (whole word) in the context sent to the LLM."""
    if not symbols:
        return float("nan")
    text = "\n".join(c.get("raw_code_content", "") for c in context_chunks)
    hits = sum(1 for s in symbols if re.search(rf"(?<![A-Za-z0-9_]){re.escape(s)}(?![A-Za-z0-9_])", text))
    return hits / len(symbols)


# --- free-text citation extraction (used to score the baseline, whose LLM cites in prose) ---------------

_PATH_LINE_RE = re.compile(
    r"`?(?P<path>[A-Za-z0-9_.\-/]+\.[A-Za-z0-9]{1,6})`?"
    r"(?:\s*(?:\(|,)?\s*(?:lines?|L)\s*(?P<start>\d+)(?:\s*[-–]\s*L?(?P<end>\d+))?\)?"
    r"|:(?P<start2>\d+)(?:-(?P<end2>\d+))?)?",
    re.IGNORECASE,
)


def extract_prose_citations(answer: str) -> list[dict]:
    """Find `path/to/file.ext` mentions with optional line numbers in free text."""
    out = []
    for m in _PATH_LINE_RE.finditer(answer):
        path = m.group("path").strip("`'\".,")
        if "/" not in path and not re.search(r"\.(py|js|jsx|ts|tsx|json|yml|yaml|md|css|html|toml|cfg)$", path):
            continue
        start = m.group("start") or m.group("start2")
        end = m.group("end") or m.group("end2") or start
        out.append({"file_path": path, "start_line": int(start) if start else None, "end_line": int(end) if end else None})
    return out


def resolve_prose_citations(cits: list[dict], line_counts: dict[str, int]) -> list[dict]:
    """Map prose file mentions to repository paths so the baseline is not penalised for writing `App.jsx`
    instead of `frontend/src/App.jsx`. Bare names that match no file and contain no '/' (e.g. `res.json` from
    `res.json()`) are not file citations and are dropped; mentions with a '/' that resolve to nothing are
    kept as-is and therefore score as invalid (fabricated paths)."""
    out = []
    for c in cits:
        fp = c["file_path"].lstrip("./")
        if fp in line_counts:
            out.append({**c, "file_path": fp})
            continue
        matches = [p for p in line_counts if p.endswith("/" + fp)]
        if len(matches) == 1:
            out.append({**c, "file_path": matches[0]})
        elif "/" in fp:
            out.append({**c, "file_path": fp})
    return out


def mean(values: Iterable[float]) -> float:
    vals = [v for v in values if v is not None and not (isinstance(v, float) and math.isnan(v))]
    return sum(vals) / len(vals) if vals else float("nan")
