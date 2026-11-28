"""Retrieval pipelines under evaluation.

Every pipeline exposes:
    index(repo, root)                 -> None
    retrieve(repo, question)          -> RetrievalOutput (full ranking + the context actually sent to the LLM)
    answer(repo, question, retrieval) -> AnswerOutput      (optional; needs an LLM)

`legacy_*` pipelines reproduce the pre-upgrade system (commit 3a3f020) from frozen code in legacy_baseline.py.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from evaluation import legacy_baseline as legacy


@dataclass
class RetrievalOutput:
    ranked: list[dict]                 # candidate chunks in final order (after fusion/rerank)
    context: list[dict]                # the chunks that would be put in the prompt
    top_score: float | None = None     # best rerank score (if a reranker ran)
    debug: dict = field(default_factory=dict)


@dataclass
class AnswerOutput:
    text: str
    citations: list[dict] | None       # system citations; None = the system has no citation mechanism
    abstained: bool | None = None      # system-declared abstention (None if the system has no such signal)
    meta: dict = field(default_factory=dict)


class DenseIndex:
    """Exact cosine search over L2-normalised vectors. Equivalent ordering to Qdrant's exact search."""

    def __init__(self) -> None:
        self.chunks: list[dict] = []
        self.matrix: np.ndarray | None = None

    def add(self, chunks: list[dict], vectors: list[list[float]]) -> None:
        arr = np.asarray(vectors, dtype=np.float32)
        arr /= np.clip(np.linalg.norm(arr, axis=1, keepdims=True), 1e-12, None)
        self.matrix = arr if self.matrix is None else np.vstack([self.matrix, arr])
        self.chunks.extend(chunks)

    def search(self, vector: list[float], limit: int) -> list[dict]:
        if self.matrix is None:
            return []
        q = np.asarray(vector, dtype=np.float32)
        q /= max(float(np.linalg.norm(q)), 1e-12)
        scores = self.matrix @ q
        order = np.argsort(-scores)[:limit]
        return [{**self.chunks[i], "score": float(scores[i])} for i in order]


def _walk_legacy(root: Path) -> list[dict]:
    chunks: list[dict] = []
    for dirpath, _dirs, files in os.walk(root):
        for name in sorted(files):
            path = os.path.join(dirpath, name)
            if legacy.is_valid_file(path):
                chunks.extend(legacy.chunk_file(path, str(root)))
    return chunks


class LegacyPipeline:
    """Pre-upgrade system: 1500-char sliding windows, MiniLM vectors, optional cross-encoder rerank (25 -> 4)."""

    def __init__(self, rerank: bool, candidates: int = 25, top_k: int = 4, llm_model: str | None = None):
        self.name = "legacy_vector_rerank" if rerank else "legacy_vector"
        self.rerank = rerank
        self.candidates = candidates
        self.top_k = top_k
        self.llm_model = llm_model
        self.indexes: dict[str, DenseIndex] = {}
        self.file_lines: dict[str, dict[str, int]] = {}
        from providers.embeddings import LocalHFEmbeddingProvider
        from providers.rerank import LocalCrossEncoderReranker
        self.embedder = LocalHFEmbeddingProvider("sentence-transformers/all-MiniLM-L6-v2")
        self.reranker = LocalCrossEncoderReranker("cross-encoder/ms-marco-MiniLM-L-6-v2") if rerank else None

    def index(self, repo: str, root: Path) -> None:
        chunks = _walk_legacy(root)
        idx = DenseIndex()
        for i in range(0, len(chunks), 100):
            batch = chunks[i:i + 100]
            idx.add(batch, self.embedder.embed_passages([legacy.embedding_text(c) for c in batch]))
        self.indexes[repo] = idx

    def retrieve(self, repo: str, question: str) -> RetrievalOutput:
        idx = self.indexes[repo]
        cands = idx.search(self.embedder.embed_query(question), self.candidates)
        top_score = None
        if self.reranker:
            scores = self.reranker.score(question, [legacy.embedding_text(c) for c in cands])
            for c, s in zip(cands, scores, strict=False):
                c["rerank_score"] = s
            cands = sorted(cands, key=lambda c: c["rerank_score"], reverse=True)
            top_score = cands[0]["rerank_score"] if cands else None
        return RetrievalOutput(ranked=cands, context=cands[: self.top_k], top_score=top_score)

    def answer(self, repo: str, question: str, retrieval: RetrievalOutput) -> AnswerOutput:
        from providers.llm import ChatMessage, build_chat_provider_from_env
        provider = build_chat_provider_from_env(model_override=self.llm_model)
        prompt = legacy.legacy_system_prompt(legacy.legacy_format_context(retrieval.context))
        result = provider.complete([ChatMessage("system", prompt), ChatMessage("user", question)])
        # The legacy UI showed every retrieved chunk as a "source"; the answer cites files in free text.
        return AnswerOutput(text=result.text, citations=None, abstained=None, meta={"model": result.model})


def build_pipeline(name: str, **kwargs: Any):
    """`config@model` pins the generation model, e.g. legacy_vector_rerank@nvidia/nemotron-3.5-lightning-30b-a3b."""
    if "@" in name:
        name, model = name.split("@", 1)
        kwargs["llm_model"] = model
    if name == "legacy_vector":
        return LegacyPipeline(rerank=False, **kwargs)
    if name == "legacy_vector_rerank":
        return LegacyPipeline(rerank=True, **kwargs)
    from evaluation.new_pipelines import build_new_pipeline
    return build_new_pipeline(name, **kwargs)
