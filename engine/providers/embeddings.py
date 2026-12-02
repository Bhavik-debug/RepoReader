"""Embedding providers.

There is intentionally NO automatic fallback between embedding models: vectors from different models live
in different spaces, so mixing them in one collection silently corrupts retrieval. Each provider exposes a
`version` string that is stored with the index; a mismatch forces a full re-index into a new collection.
If query embedding fails at question time, retrieval degrades to lexical-only instead (see retrieval/).
"""
from __future__ import annotations

import hashlib
import logging
import os
import re
import threading

import httpx

from config import Settings, is_hosted_url
from providers.base import (ProviderError, RetryPolicy, _is_native_load_block, classify_http_error,
                            enforce_hosted_policy, load_native_model, with_retries)

logger = logging.getLogger("RepoReader.embeddings")


def _slug(model: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", model.lower()).strip("-")
    return f"{s[:40]}-{hashlib.sha1(model.encode(), usedforsecurity=False).hexdigest()[:6]}"


class LocalHFEmbeddingProvider:
    """Sentence-transformers style bi-encoder on CPU (mean pooling + L2 norm). Nothing leaves the machine."""

    hosted = False
    _lock = threading.Lock()
    _cache: dict[str, tuple] = {}

    def __init__(self, model_id: str, batch_size: int = 64, max_tokens: int = 512):
        self.model_id = model_id
        self.batch_size = batch_size
        # Truncation length is part of the vector space: a different value gets a different version (and
        # therefore a separate collection), so vectors produced with different limits are never mixed.
        self.max_tokens = max_tokens
        self._dim: int | None = None

    @property
    def version(self) -> str:
        suffix = "" if self.max_tokens == 512 else f"-t{self.max_tokens}"
        return f"local-{_slug(self.model_id)}{suffix}"

    def _load(self):
        with self._lock:
            if self.model_id not in self._cache:
                logger.info("Loading local embedding model '%s'", self.model_id)
                tok, model = load_native_model(self._load_uncached, "embedding model")
                model.eval()
                self._cache[self.model_id] = (tok, model)
            return self._cache[self.model_id]

    def _load_uncached(self):
        from transformers import AutoModel, AutoTokenizer
        try:  # cache first: startup must not depend on huggingface.co being reachable
            return (AutoTokenizer.from_pretrained(self.model_id, local_files_only=True),
                    AutoModel.from_pretrained(self.model_id, local_files_only=True))
        except Exception as exc:  # noqa: BLE001
            if _is_native_load_block(exc):
                raise  # a blocked DLL is not a cache miss; let load_native_model retry it
            return AutoTokenizer.from_pretrained(self.model_id), AutoModel.from_pretrained(self.model_id)

    def is_loaded(self) -> bool:
        return self.model_id in self._cache

    def _embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        import torch
        import torch.nn.functional as F
        tok, model = self._load()
        # Batch texts of similar length together: padding to the longest item in a batch is wasted compute.
        # Mean pooling ignores padding, so the vectors are identical to unsorted batching (verified: cos = 1.0).
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))
        out: list[list[float] | None] = [None] * len(texts)
        for i in range(0, len(order), self.batch_size):
            idx = order[i:i + self.batch_size]
            enc = tok([texts[j] for j in idx], padding=True, truncation=True, max_length=self.max_tokens,
                      return_tensors="pt")
            with torch.inference_mode():
                tokens = model(**enc)[0]
            mask = enc["attention_mask"].unsqueeze(-1).expand(tokens.size()).float()
            pooled = torch.sum(tokens * mask, 1) / torch.clamp(mask.sum(1), min=1e-9)
            for j, v in zip(idx, F.normalize(pooled, p=2, dim=1).tolist(), strict=True):
                out[j] = v
        self._dim = len(out[0])
        return out  # type: ignore[return-value]

    # The MiniLM family is symmetric: queries and passages are embedded the same way.
    def embed_passages(self, texts: list[str]) -> list[list[float]]:
        return self._embed(texts)

    def embed_query(self, text: str) -> list[float]:
        return self._embed([text])[0]

    @property
    def dim(self) -> int:
        if self._dim is None:
            self._dim = len(self.embed_query("dimension probe"))
        return self._dim


class NvidiaEmbeddingProvider:
    """NVIDIA NIM hosted embeddings (OpenAI-compatible /v1/embeddings with NVIDIA's `input_type`).

    Asymmetric retrieval model: repository chunks are embedded with input_type="passage" and user questions
    with input_type="query". Using the wrong type measurably hurts retrieval.
    """

    def __init__(self, model: str, base_url: str, api_key: str, settings: Settings, batch_size: int = 32,
                 transport: httpx.BaseTransport | None = None, concurrency: int = 2):
        enforce_hosted_policy(settings.allow_hosted_inference, is_hosted_url(base_url), f"Embedding model '{model}'", base_url)
        if not api_key:
            raise ProviderError("config", "Embedding API key missing (set NVIDIA_API_KEY).")
        self.model_id = model
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.batch_size = batch_size
        self.hosted = is_hosted_url(base_url)
        self.retry = RetryPolicy(max_attempts=4)
        self._transport = transport
        self._dim: int | None = None
        # Bounded parallel requests: hosted embedding latency is network-bound, so a few requests in flight
        # raise throughput; 429s are still handled per request by the retry policy (Retry-After honoured).
        self.concurrency = max(1, concurrency)

    @property
    def version(self) -> str:
        return f"nvidia-{_slug(self.model_id)}"

    def is_loaded(self) -> bool:
        return True

    def _call(self, texts: list[str], input_type: str) -> list[list[float]]:
        payload = {"model": self.model_id, "input": texts, "input_type": input_type,
                   "encoding_format": "float", "truncate": "END"}

        def call() -> list[list[float]]:
            with httpx.Client(timeout=httpx.Timeout(60.0, connect=10.0), transport=self._transport) as client:
                resp = client.post(f"{self.base_url}/embeddings", json=payload,
                                   headers={"Authorization": f"Bearer {self.api_key}", "Accept": "application/json"})
            if resp.status_code != 200:
                raise classify_http_error(resp, "NVIDIA embeddings")
            try:
                data = sorted(resp.json()["data"], key=lambda d: d["index"])
                vectors = [d["embedding"] for d in data]
            except (ValueError, KeyError, TypeError) as exc:
                raise ProviderError("bad_response", "NVIDIA embeddings returned a malformed response.") from exc
            if len(vectors) != len(texts) or any(not v for v in vectors):
                raise ProviderError("bad_response", "NVIDIA embeddings returned the wrong number of vectors.")
            return vectors

        return with_retries(call, "NVIDIA embeddings", self.retry)

    def _embed_isolating(self, texts: list[str]) -> list[list[float] | None]:
        """NVIDIA's hosted endpoint screens content and rejects the WHOLE batch (HTTP 422) if any input is
        flagged. Bisect to isolate the flagged input(s); they get no vector (None) instead of failing the
        entire indexing job. Callers keep such chunks searchable lexically."""
        try:
            return list(self._call(texts, "passage"))
        except ProviderError as err:
            if err.status != 422:
                raise
            if len(texts) == 1:
                logger.warning("One chunk was rejected by the embedding provider's content screening; "
                               "it will be searchable lexically only.")
                return [None]
            mid = len(texts) // 2
            return self._embed_isolating(texts[:mid]) + self._embed_isolating(texts[mid:])

    def embed_passages(self, texts: list[str]) -> list[list[float] | None]:
        batches = [texts[i:i + self.batch_size] for i in range(0, len(texts), self.batch_size)]
        if self.concurrency > 1 and len(batches) > 1:
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=self.concurrency) as pool:
                results = list(pool.map(self._embed_isolating, batches))  # map preserves order
        else:
            results = [self._embed_isolating(b) for b in batches]
        out: list[list[float] | None] = [v for r in results for v in r]
        first = next((v for v in out if v is not None), None)
        if first is not None:
            self._dim = len(first)
        return out

    def embed_query(self, text: str) -> list[float]:
        v = self._call([text], "query")[0]
        self._dim = len(v)
        return v

    @property
    def dim(self) -> int:
        if self._dim is None:
            self._dim = len(self.embed_query("dimension probe"))
        return self._dim


def build_embedding_provider(settings: Settings):
    if settings.embedding_provider == "nvidia":
        return NvidiaEmbeddingProvider(settings.embedding_model, settings.embedding_base_url,
                                       settings.embedding_api_key, settings, settings.embedding_batch_size,
                                       concurrency=settings.embedding_concurrency)
    if settings.embedding_provider == "local":
        return LocalHFEmbeddingProvider(settings.embedding_model, batch_size=settings.local_embedding_batch_size,
                                        max_tokens=settings.local_embedding_max_tokens)
    raise ProviderError("config", f"Unknown EMBEDDING_PROVIDER '{settings.embedding_provider}' (use local|nvidia).")


# Silence HF tokenizers fork warning in the threadpool.
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")
