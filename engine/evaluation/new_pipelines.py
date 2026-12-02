"""Evaluation adapters for the upgraded pipeline. They run the PRODUCTION code paths (index_repository,
HybridRetriever, prompt/citation validation) against an in-memory Qdrant and a temporary data dir.

For a fair comparison with the legacy baseline (4 chunks in the prompt), every comparison config uses
top_k=4 unless its name ends in `_prod` (production defaults: up to 6 chunks / 14k chars).
"""
from __future__ import annotations

import dataclasses
import tempfile
from pathlib import Path

from answer.citations import apply_validation, citation_record, validate_answer, validate_chunk
from answer.prompt import build_messages
from config import Settings
from evaluation.pipelines import AnswerOutput, RetrievalOutput
from indexing.pipeline import index_repository
from indexing.store import RepoStore
from providers.embeddings import LocalHFEmbeddingProvider, NvidiaEmbeddingProvider
from providers.llm import ChatMessage, build_chat_provider
from providers.rerank import FallbackReranker, LocalCrossEncoderReranker, NvidiaReranker
from retrieval.retriever import HybridRetriever
from vector_db import QdrantManager

CONFIGS = {
    #  name                      embed     vector lexical exact  rerank
    "ast_vector":               ("local",  True,  False,  False, None),
    "ast_vector_rerank":        ("local",  True,  False,  False, "local"),
    "lexical_only":             ("local",  False, True,   True,  None),
    "hybrid":                   ("local",  True,  True,   True,  None),
    "hybrid_local_rerank":      ("local",  True,  True,   True,  "local"),
    "hybrid_nvidia_rerank":     ("local",  True,  True,   True,  "nvidia"),
    "ast_vector_nvembed":       ("nvidia", True,  False,  False, None),
    "hybrid_nvembed":           ("nvidia", True,  True,   True,  None),
    "hybrid_nvembed_nvidia_rerank": ("nvidia", True, True,  True,  "nvidia"),
}


_EMB_CACHE: dict[tuple[str, str], list[float]] = {}


class CachingEmbedder:
    """Process-wide passage-embedding cache so configs sharing an embedding model do not re-embed (and do not
    re-spend hosted API quota on) identical chunks. Index timings of later configs therefore reflect the cache."""

    def __init__(self, inner):
        self.inner = inner
        self.model_id, self.hosted = inner.model_id, inner.hosted

    @property
    def version(self) -> str:
        return self.inner.version

    def is_loaded(self) -> bool:
        return self.inner.is_loaded()

    def embed_passages(self, texts):
        import hashlib
        keys = [(self.inner.version, hashlib.sha256(t.encode()).hexdigest()) for t in texts]  # version, not model id: truncation changes vectors
        missing = [i for i, k in enumerate(keys) if k not in _EMB_CACHE]
        if missing:
            vecs = self.inner.embed_passages([texts[i] for i in missing])
            for i, v in zip(missing, vecs, strict=True):
                _EMB_CACHE[keys[i]] = v
        return [_EMB_CACHE[k] for k in keys]

    def embed_query(self, text):
        return self.inner.embed_query(text)


class NewPipeline:
    def __init__(self, name: str, llm_model: str | None = None):
        base = name[:-5] if name.endswith("_prod") else name
        max_tokens = 512   # explicit in eval names: `_t256` = 256-token truncation (the new default)
        if base.endswith("_t256"):
            base, max_tokens = base[:-5], 256
        if base not in CONFIGS:
            raise KeyError(f"Unknown pipeline '{name}'. Known: {', '.join(CONFIGS)} (+ _prod variants)")
        emb, vec, lex, exact, rr = CONFIGS[base]
        s = Settings.from_env()
        if not name.endswith("_prod"):
            s = dataclasses.replace(s, top_k=4, context_max_chars=10_000, max_chunks_per_file=4)
        self.settings = s
        self.name = name
        self.llm_model = llm_model
        self.embedder = (NvidiaEmbeddingProvider("nvidia/nemotron-3.5-embed-1b", s.embedding_base_url,
                                                 s.embedding_api_key, s, batch_size=32)
                         if emb == "nvidia" else LocalHFEmbeddingProvider("sentence-transformers/all-MiniLM-L6-v2",
                                                                          max_tokens=max_tokens))
        self.embedder = CachingEmbedder(self.embedder)
        local_rr = LocalCrossEncoderReranker("cross-encoder/ms-marco-MiniLM-L-6-v2")
        # NVIDIA rerank is wrapped exactly as in production (local cross-encoder fallback); which model scored
        # each query is recorded, so a mostly-fallback run cannot pass as an NVIDIA result.
        self.reranker = {None: None, "local": local_rr}[rr] if rr != "nvidia" else FallbackReranker(
            NvidiaReranker("nvidia/nemotron-3.5-rerank-8b", s.rerank_url, s.rerank_api_key, s), local_rr)
        self.tmp = tempfile.TemporaryDirectory(prefix="rr_eval_")
        self.store = RepoStore(Path(self.tmp.name))
        self.vstore = QdrantManager(":memory:")
        self.retriever = HybridRetriever(s, self.store, self.vstore, self.embedder, self.reranker,
                                         use_vector=vec, use_lexical=lex, use_exact=exact)
        self.stats: dict = {}

    def describe(self) -> dict:
        return {"embedding": self.embedder.model_id, "reranker": getattr(self.reranker, "name", None),
                "vector": self.retriever.use_vector, "lexical": self.retriever.use_lexical,
                "exact": self.retriever.use_exact, "top_k": self.settings.top_k,
                "context_max_chars": self.settings.context_max_chars, "index_stats": self.stats}

    def index(self, repo: str, root: Path) -> None:
        st = index_repository(repo, root, embedder=self.embedder, vstore=self.vstore, store=self.store, mode="full")
        self.stats[repo] = {"files": st.files_indexed, "chunks": st.chunks_total, "parsers": st.parsers,
                            "redactions": st.redactions, "chunks_without_vector": st.chunks_without_vector}

    def retrieve(self, repo: str, question: str) -> RetrievalOutput:
        r = self.retriever.retrieve(repo, question)
        return RetrievalOutput(ranked=r.ranked, context=r.context, top_score=r.top_score, debug=r.debug)

    def answer(self, repo: str, question: str, retrieval: RetrievalOutput) -> AnswerOutput:
        manifest = self.store.load_manifest(repo)
        read = lambda p: self.store.read_source(repo, p, manifest)  # noqa: E731
        verified = [c for c in retrieval.context if validate_chunk(c, manifest, read).ok]
        citations = [citation_record(i, c) for i, c in enumerate(verified, 1)]
        msgs = build_messages(question, verified)
        provider = build_chat_provider(self.settings, model_override=self.llm_model)
        res = provider.complete([ChatMessage(m["role"], m["content"]) for m in msgs])
        v = validate_answer(res.text, citations, set(manifest["files"]))
        apply_validation(citations, v)
        cited = [{k: c[k] for k in ("file_path", "start_line", "end_line", "symbol_name")} for c in citations if c["cited"]]
        return AnswerOutput(text=res.text, citations=cited, abstained=v.abstained,
                            meta={"model": res.model, "fallback": res.used_fallback, "validation": v.to_dict(),
                                  "dropped_unverified_chunks": len(retrieval.context) - len(verified)})


def build_new_pipeline(name: str, **kwargs) -> NewPipeline:
    return NewPipeline(name, **kwargs)
