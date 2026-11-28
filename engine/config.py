"""Engine configuration, read once from the environment (root .env).

Every model ID, endpoint and limit is configurable. Secrets are only ever read here and handed to provider
objects; they are never logged or returned by any endpoint (see Settings.public_view()).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

NVIDIA_INTEGRATE_BASE = "https://integrate.api.nvidia.com/v1"
NVIDIA_RERANK_URL = "https://ai.api.nvidia.com/v1/retrieval/nvidia/nemotron-3.5-rerank-8b/reranking"

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1", "0.0.0.0", "host.docker.internal"}


def _bool(name: str, default: bool) -> bool:
    v = os.getenv(name)
    return default if v is None or v == "" else v.strip().lower() in {"1", "true", "yes", "on"}


def _int(name: str, default: int) -> int:
    v = os.getenv(name)
    return default if not v else int(v)


def _float(name: str, default: float) -> float:
    v = os.getenv(name)
    return default if not v else float(v)


def _str(name: str, default: str = "") -> str:
    v = os.getenv(name)
    return default if v is None else v.strip()


def is_hosted_url(url: str) -> bool:
    """True if the URL points anywhere other than this machine (i.e. data leaves the host)."""
    host = (urlparse(url).hostname or "").lower()
    return bool(host) and host not in LOCAL_HOSTS


@dataclass
class ChatModelConfig:
    base_url: str
    model: str
    api_key: str = field(repr=False, default="")

    @property
    def hosted(self) -> bool:
        return is_hosted_url(self.base_url)


@dataclass
class Settings:
    # --- privacy policy ---
    allow_hosted_inference: bool = False

    # --- generation ---
    llm: ChatModelConfig | None = None
    llm_fallback: ChatModelConfig | None = None
    llm_max_tokens: int = 2048
    llm_temperature: float = 0.2
    llm_enable_thinking: bool = False
    llm_system_role_supported: bool = True
    llm_timeout_s: float = 90.0
    llm_connect_timeout_s: float = 10.0
    llm_max_retries: int = 2

    # --- embeddings ---
    embedding_provider: str = "local"          # local | nvidia
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_base_url: str = NVIDIA_INTEGRATE_BASE
    embedding_api_key: str = field(repr=False, default="")
    embedding_batch_size: int = 32
    embedding_concurrency: int = 2
    local_embedding_batch_size: int = 64
    # 256 = the MiniLM model card's limit; measured 2.1x faster indexing with no retrieval regression
    # (eval/reports/retrieval_perf_check.md). 512 reproduces the pre-optimization vectors.
    local_embedding_max_tokens: int = 256

    # --- reranking ---
    rerank_provider: str = "local"             # local | nvidia | none
    rerank_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    rerank_url: str = NVIDIA_RERANK_URL
    rerank_api_key: str = field(repr=False, default="")
    rerank_fallback_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"

    # --- retrieval ---
    vector_candidates: int = 40
    lexical_candidates: int = 40
    rerank_candidates: int = 30
    top_k: int = 6
    context_max_chars: int = 14000
    rrf_k: int = 60
    max_chunks_per_file: int = 3

    # --- service ---
    engine_api_key: str = field(repr=False, default="")
    callback_secret: str = field(repr=False, default="")
    data_dir: Path = Path(__file__).resolve().parent / "data"
    qdrant_host: str = ":memory:"
    qdrant_api_key: str = field(repr=False, default="")
    max_repo_zip_bytes: int = 200 * 1024 * 1024
    max_repo_files: int = 20000
    max_extracted_bytes: int = 500 * 1024 * 1024
    max_question_chars: int = 2000

    @classmethod
    def from_env(cls) -> Settings:
        nvidia_key = _str("NVIDIA_API_KEY") or _str("LLM_API_KEY")
        llm_base = _str("LLM_API_BASE_URL", NVIDIA_INTEGRATE_BASE)
        llm_key = _str("LLM_API_KEY") or (nvidia_key if "nvidia.com" in llm_base else "")
        llm = ChatModelConfig(llm_base, _str("LLM_MODEL", "nvidia/nemotron-3.5-super-vl-120b-a12b"), llm_key)

        fb_model = _str("LLM_FALLBACK_MODEL", "nvidia/nemotron-3.5-lightning-30b-a3b")
        fb_base = _str("LLM_FALLBACK_API_BASE_URL", llm_base)
        fb_key = _str("LLM_FALLBACK_API_KEY") or (llm_key if fb_base == llm_base else "")
        fallback = ChatModelConfig(fb_base, fb_model, fb_key) if fb_model else None

        emb_provider = _str("EMBEDDING_PROVIDER", "local").lower()
        default_emb = "nvidia/nemotron-3.5-embed-1b" if emb_provider == "nvidia" else _str(
            "HF_EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2")
        rerank_provider = _str("RERANK_PROVIDER", "local").lower()
        default_rerank = "nvidia/nemotron-3.5-rerank-8b" if rerank_provider == "nvidia" else "cross-encoder/ms-marco-MiniLM-L-6-v2"
        rerank_model = _str("RERANK_MODEL", default_rerank)
        if rerank_provider == "local" and rerank_model == "":
            rerank_provider = "none"  # legacy behaviour: RERANK_MODEL="" disabled reranking

        return cls(
            allow_hosted_inference=_bool("ALLOW_HOSTED_INFERENCE", False),
            llm=llm,
            llm_fallback=fallback,
            llm_max_tokens=_int("LLM_MAX_TOKENS", 2048),
            llm_temperature=_float("LLM_TEMPERATURE", 0.2),
            llm_enable_thinking=_bool("LLM_ENABLE_THINKING", False),
            llm_system_role_supported=_bool("LLM_SYSTEM_ROLE_SUPPORTED", True),
            llm_timeout_s=_float("LLM_TIMEOUT_SECONDS", 90.0),
            llm_max_retries=_int("LLM_MAX_RETRIES", 2),
            embedding_provider=emb_provider,
            embedding_model=_str("EMBEDDING_MODEL", default_emb) or default_emb,
            embedding_base_url=_str("EMBEDDING_API_BASE_URL", NVIDIA_INTEGRATE_BASE),
            embedding_api_key=_str("EMBEDDING_API_KEY") or nvidia_key,
            embedding_batch_size=_int("EMBEDDING_BATCH_SIZE", 32),
            embedding_concurrency=_int("EMBEDDING_CONCURRENCY", 2),
            local_embedding_batch_size=_int("LOCAL_EMBEDDING_BATCH_SIZE", 64),
            local_embedding_max_tokens=_int("LOCAL_EMBEDDING_MAX_TOKENS", 256),
            rerank_provider=rerank_provider,
            rerank_model=rerank_model,
            rerank_url=_str("RERANK_API_URL", NVIDIA_RERANK_URL),
            rerank_api_key=_str("RERANK_API_KEY") or nvidia_key,
            vector_candidates=_int("VECTOR_CANDIDATES", 40),
            lexical_candidates=_int("LEXICAL_CANDIDATES", 40),
            rerank_candidates=_int("RETRIEVAL_CANDIDATES", 30),
            top_k=_int("RETRIEVAL_TOP_K", 6),
            context_max_chars=_int("CONTEXT_MAX_CHARS", 14000),
            max_chunks_per_file=_int("MAX_CHUNKS_PER_FILE", 3),
            engine_api_key=_str("ENGINE_API_KEY"),
            callback_secret=_str("ENGINE_CALLBACK_SECRET") or _str("ENGINE_API_KEY"),
            data_dir=Path(_str("ENGINE_DATA_DIR") or (Path(__file__).resolve().parent / "data")),
            qdrant_host=_str("QDRANT_HOST", ":memory:") or ":memory:",
            qdrant_api_key=_str("QDRANT_API_KEY"),
            max_question_chars=_int("MAX_QUESTION_CHARS", 2000),
        )

    def public_view(self) -> dict:
        """Configuration that is safe to expose (no keys, only whether they are set)."""
        def chat(c: ChatModelConfig | None) -> dict | None:
            if not c:
                return None
            return {"model": c.model, "base_url": c.base_url, "hosted": c.hosted, "key_configured": bool(c.api_key)}

        return {
            "allow_hosted_inference": self.allow_hosted_inference,
            "llm": chat(self.llm),
            "llm_fallback": chat(self.llm_fallback),
            "embedding": {"provider": self.embedding_provider, "model": self.embedding_model,
                          "hosted": self.embedding_provider == "nvidia",
                          "key_configured": bool(self.embedding_api_key) if self.embedding_provider == "nvidia" else None},
            "rerank": {"provider": self.rerank_provider, "model": self.rerank_model,
                       "hosted": self.rerank_provider == "nvidia",
                       "key_configured": bool(self.rerank_api_key) if self.rerank_provider == "nvidia" else None},
            "retrieval": {"vector_candidates": self.vector_candidates, "lexical_candidates": self.lexical_candidates,
                          "rerank_candidates": self.rerank_candidates, "top_k": self.top_k,
                          "context_max_chars": self.context_max_chars},
        }
