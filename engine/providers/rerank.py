"""Rerankers: score (query, passage) pairs jointly. Only a bounded candidate set is ever reranked."""
from __future__ import annotations

import logging
import threading

import httpx

from config import Settings, is_hosted_url
from providers.base import (ProviderError, RetryPolicy, _is_native_load_block, classify_http_error,
                            enforce_hosted_policy, load_native_model, with_retries)

logger = logging.getLogger("RepoReader.rerank")

MAX_RERANK_PASSAGES = 64   # hard ceiling per request; callers pass ~30


class LocalCrossEncoderReranker:
    hosted = False
    _lock = threading.Lock()
    _cache: dict[str, object] = {}

    def __init__(self, model_id: str):
        self.model_id = model_id
        self.name = f"local:{model_id}"

    def _load(self):
        with self._lock:
            if self.model_id not in self._cache:
                logger.info("Loading local cross-encoder '%s'", self.model_id)
                self._cache[self.model_id] = load_native_model(self._load_uncached, "reranker model")
            return self._cache[self.model_id]

    def _load_uncached(self):
        from sentence_transformers import CrossEncoder
        try:
            return CrossEncoder(self.model_id, max_length=512, local_files_only=True)
        except Exception as exc:  # noqa: BLE001
            if _is_native_load_block(exc):
                raise  # a blocked DLL is not a cache miss; let load_native_model retry it
            return CrossEncoder(self.model_id, max_length=512)

    def is_loaded(self) -> bool:
        return self.model_id in self._cache

    def score(self, query: str, passages: list[str]) -> list[float]:
        if not passages:
            return []
        model = self._load()
        return [float(s) for s in model.predict([(query, p) for p in passages[:MAX_RERANK_PASSAGES]])]


class NvidiaReranker:
    """NVIDIA NIM hosted reranker (nvidia/nemotron-3.5-rerank-8b).

    Request:  {"model", "query": {"text"}, "passages": [{"text"}], "truncate": "END"}
    Response: {"rankings": [{"index", "logit"}]}  (sorted by relevance; we map back to input order)
    """

    def __init__(self, model: str, url: str, api_key: str, settings: Settings,
                 transport: httpx.BaseTransport | None = None):
        enforce_hosted_policy(settings.allow_hosted_inference, is_hosted_url(url), f"Reranker '{model}'", url)
        if not api_key:
            raise ProviderError("config", "Rerank API key missing (set NVIDIA_API_KEY).")
        self.model_id = model
        self.url = url
        self.api_key = api_key
        self.hosted = is_hosted_url(url)
        self.name = f"nvidia:{model}"
        self.retry = RetryPolicy(max_attempts=3)
        self._transport = transport

    def is_loaded(self) -> bool:
        return True

    def score(self, query: str, passages: list[str]) -> list[float]:
        if not passages:
            return []
        passages = passages[:MAX_RERANK_PASSAGES]
        payload = {"model": self.model_id, "query": {"text": query},
                   "passages": [{"text": p} for p in passages], "truncate": "END"}

        def call() -> list[float]:
            with httpx.Client(timeout=httpx.Timeout(30.0, connect=10.0), transport=self._transport) as client:
                resp = client.post(self.url, json=payload,
                                   headers={"Authorization": f"Bearer {self.api_key}", "Accept": "application/json"})
            if resp.status_code != 200:
                raise classify_http_error(resp, "NVIDIA rerank")
            try:
                rankings = resp.json()["rankings"]
                scores = [float("-inf")] * len(passages)
                for r in rankings:
                    scores[int(r["index"])] = float(r["logit"])
            except (ValueError, KeyError, TypeError, IndexError) as exc:
                raise ProviderError("bad_response", "NVIDIA rerank returned a malformed response.") from exc
            if any(s == float("-inf") for s in scores):
                raise ProviderError("bad_response", "NVIDIA rerank did not score every passage.")
            return scores

        return with_retries(call, "NVIDIA rerank", self.retry)


class FallbackReranker:
    """Hosted reranker with a local cross-encoder fallback. A single request is always scored by ONE model,
    so scores within a ranking stay comparable."""

    def __init__(self, primary, fallback):
        self.primary = primary
        self.fallback = fallback
        self.hosted = getattr(primary, "hosted", False)
        self.name = primary.name
        self.last_used = primary.name

    def is_loaded(self) -> bool:
        return self.primary.is_loaded()

    def score(self, query: str, passages: list[str]) -> list[float]:
        try:
            self.last_used = self.primary.name
            return self.primary.score(query, passages)
        except ProviderError as err:
            if not self.fallback:
                raise
            logger.warning("Reranker %s failed (%s); using %s", self.primary.name, err.kind, self.fallback.name)
            self.last_used = self.fallback.name
            return self.fallback.score(query, passages)


def build_reranker(settings: Settings):
    if settings.rerank_provider == "none":
        return None
    if settings.rerank_provider == "local":
        return LocalCrossEncoderReranker(settings.rerank_model)
    if settings.rerank_provider == "nvidia":
        fallback = LocalCrossEncoderReranker(settings.rerank_fallback_model) if settings.rerank_fallback_model else None
        return FallbackReranker(NvidiaReranker(settings.rerank_model, settings.rerank_url, settings.rerank_api_key, settings),
                                fallback)
    raise ProviderError("config", f"Unknown RERANK_PROVIDER '{settings.rerank_provider}' (use local|nvidia|none).")
