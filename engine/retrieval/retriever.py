"""Hybrid retrieval: dense vectors + BM25 + exact identifier/path matches -> RRF -> rerank -> context.

    question ─┬─ embed(query) ─ Qdrant (repo-filtered) ─────── top V ─┐
              ├─ BM25 over code-aware tokens ─────────────────── top L ─┼─ RRF ─ top R ─ reranker ─ context
              └─ exact symbol / file-path mentions ───────────── top E ─┘           (bounded)   (budgeted)

Failure handling: if query embedding fails, retrieval continues lexical-only; if the reranker fails, the
fused order is used. Both are reported in `debug.degraded` so the answer can say so.
"""
from __future__ import annotations

import logging
import re
import threading
import time
from dataclasses import dataclass, field

from config import Settings
from indexing.store import RepoStore
from providers.base import ProviderError
from retrieval.fusion import reciprocal_rank_fusion, select_context
from retrieval.lexical import BM25Index
from vector_db import QdrantManager

logger = logging.getLogger("RepoReader.retrieval")

_FOLLOWUP_RE = re.compile(r"\b(it|its|this|that|these|those|they|them|there|above|previous|same|the function|the file)\b", re.I)


@dataclass
class RetrievalResult:
    ranked: list[dict]
    context: list[dict]
    top_score: float | None = None
    debug: dict = field(default_factory=dict)


def rerank_text(c: dict, max_chars: int = 2500) -> str:
    head = f"File: {c['file_path']}"
    if c.get("symbol_name"):
        head += f"\nSymbol: {c.get('symbol_type')} {c['symbol_name']}"
    return f"{head}\n{c.get('raw_code_content', '')[:max_chars]}"


def retrieval_query(question: str, history: list[dict] | None) -> str:
    """Short referential follow-ups ("what calls it?") are expanded with the previous user question."""
    if not history:
        return question
    prev = next((m["content"] for m in reversed(history) if m.get("role") == "user"), None)
    if prev and len(question.split()) <= 14 and _FOLLOWUP_RE.search(question):
        return f"{prev}\n{question}"
    return question


class HybridRetriever:
    def __init__(self, settings: Settings, store: RepoStore, vstore: QdrantManager, embedder, reranker,
                 use_vector: bool = True, use_lexical: bool = True, use_exact: bool = True):
        self.s = settings
        self.store, self.vstore, self.embedder, self.reranker = store, vstore, embedder, reranker
        self.use_vector, self.use_lexical, self.use_exact = use_vector, use_lexical, use_exact
        self._bm25: dict[str, tuple[float, BM25Index]] = {}
        self._lock = threading.Lock()

    def lexical_index(self, repo_id: str) -> BM25Index:
        mtime = self.store.chunks_mtime(repo_id)
        with self._lock:
            cached = self._bm25.get(repo_id)
            if cached and cached[0] == mtime:
                return cached[1]
        idx = BM25Index(self.store.load_chunks(repo_id))
        with self._lock:
            self._bm25[repo_id] = (mtime, idx)
            if len(self._bm25) > 16:  # bounded cache
                self._bm25.pop(next(iter(self._bm25)))
        return idx

    def invalidate(self, repo_id: str) -> None:
        with self._lock:
            self._bm25.pop(repo_id, None)

    def retrieve(self, repo_id: str, question: str, history: list[dict] | None = None,
                 rerank: bool = True) -> RetrievalResult:
        t0 = time.time()
        manifest = self.store.load_manifest(repo_id)
        if not manifest:
            raise FileNotFoundError("Repository is not indexed.")
        query = retrieval_query(question, history)
        debug: dict = {"query": query if query != question else None, "degraded": [], "timings_ms": {}}
        lists: list[list[str]] = []
        weights: list[float] = []
        by_id: dict[str, dict] = {}

        # Vectors from a different embedding model/settings live in a different space: never compare against them.
        stale_vectors = manifest.get("embedding_version") not in (None, getattr(self.embedder, "version", None))
        if self.use_vector and stale_vectors:
            debug["degraded"].append("embedding_settings_changed_sync_required")
        if self.use_vector and not stale_vectors:
            t = time.time()
            try:
                qv = self.embedder.embed_query(query)
                hits = self.vstore.search(manifest["collection"], repo_id, qv, self.s.vector_candidates)
                for h in hits:
                    by_id.setdefault(h["chunk_id"], h)
                lists.append([h["chunk_id"] for h in hits])
                weights.append(1.0)
                debug["vector_hits"] = len(hits)
            except (ProviderError, Exception) as exc:  # noqa: BLE001 - degrade to lexical-only
                logger.warning("Vector retrieval unavailable (%s); continuing lexical-only", type(exc).__name__)
                debug["degraded"].append("vector_search_unavailable")
            debug["timings_ms"]["vector"] = round((time.time() - t) * 1000)

        if self.use_lexical or self.use_exact:
            t = time.time()
            idx = self.lexical_index(repo_id)
            if self.use_lexical:
                lex = idx.search(query, self.s.lexical_candidates)
                lists.append([idx.chunks[i]["chunk_id"] for i, _ in lex])
                weights.append(1.0)
                for i, _ in lex:
                    by_id.setdefault(idx.chunks[i]["chunk_id"], idx.chunks[i])
                debug["lexical_hits"] = len(lex)
            if self.use_exact:
                ex = idx.exact_matches(question, 20)
                if ex:
                    lists.append([idx.chunks[i]["chunk_id"] for i, _ in ex])
                    weights.append(1.0)
                    for i, _ in ex:
                        by_id.setdefault(idx.chunks[i]["chunk_id"], idx.chunks[i])
                debug["exact_hits"] = len(ex)
            debug["timings_ms"]["lexical"] = round((time.time() - t) * 1000)

        fused = reciprocal_rank_fusion(lists, k=self.s.rrf_k, weights=weights)
        ranked = []
        for cid, score in fused:
            c = dict(by_id[cid])
            c["fused_score"] = score
            ranked.append(c)

        top_score = None
        if rerank and self.reranker is not None and ranked:
            t = time.time()
            head = ranked[: self.s.rerank_candidates]
            try:
                scores = self.reranker.score(question, [rerank_text(c) for c in head])
                for c, s in zip(head, scores, strict=False):
                    c["rerank_score"] = s
                head.sort(key=lambda c: -c["rerank_score"])
                ranked = head + ranked[self.s.rerank_candidates:]
                top_score = head[0]["rerank_score"]
                debug["reranker"] = getattr(self.reranker, "last_used", None) or getattr(self.reranker, "name", None)
            except Exception as exc:  # noqa: BLE001
                logger.warning("Reranker failed (%s %s); using fused order", type(exc).__name__, getattr(exc, "kind", ""))
                debug["degraded"].append("rerank_unavailable")
            debug["timings_ms"]["rerank"] = round((time.time() - t) * 1000)

        context = select_context(ranked, self.s.top_k, self.s.context_max_chars, self.s.max_chunks_per_file)
        debug["timings_ms"]["total"] = round((time.time() - t0) * 1000)
        debug["candidates"] = len(ranked)
        return RetrievalResult(ranked=ranked, context=context, top_score=top_score, debug=debug)
