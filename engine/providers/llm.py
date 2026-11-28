"""Chat-completion providers.

OpenAICompatibleChatProvider speaks the OpenAI /chat/completions protocol, which NVIDIA NIM
(https://integrate.api.nvidia.com/v1) implements; the same class also serves Ollama/vLLM/OpenAI for a
local or alternative fallback. FallbackChatProvider tries the primary model and switches to the fallback
when the primary fails *before streaming any token* (a half-streamed answer is never silently spliced).
"""
from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass, field
from collections.abc import AsyncIterator, Iterable

import httpx

from config import ChatModelConfig, Settings
from providers.base import (
    CircuitBreaker,
    ProviderError,
    RetryPolicy,
    classify_exception,
    classify_http_error,
    enforce_hosted_policy,
    with_retries,
)

logger = logging.getLogger("RepoReader.llm")


@dataclass
class ChatMessage:
    role: str
    content: str


@dataclass
class StreamEvent:
    type: str            # "provider" | "token" | "reasoning" | "finish"
    data: object = None


@dataclass
class CompletionResult:
    text: str
    model: str
    provider: str
    finish_reason: str | None = None
    used_fallback: bool = False
    usage: dict = field(default_factory=dict)


class OpenAICompatibleChatProvider:
    def __init__(self, cfg: ChatModelConfig, settings: Settings, label: str = "primary",
                 transport: httpx.BaseTransport | None = None,
                 async_transport: httpx.AsyncBaseTransport | None = None):
        enforce_hosted_policy(settings.allow_hosted_inference, cfg.hosted, f"LLM '{cfg.model}'", cfg.base_url)
        self.cfg = cfg
        self.settings = settings
        self.label = label
        self.model = cfg.model
        self.hosted = cfg.hosted
        self.name = "NVIDIA NIM" if "nvidia.com" in cfg.base_url else "LLM provider"
        self.retry = RetryPolicy(max_attempts=max(1, settings.llm_max_retries + 1))
        self._timeout = httpx.Timeout(settings.llm_timeout_s, connect=settings.llm_connect_timeout_s)
        self._transport = transport
        self._async_transport = async_transport

    # -- request construction ------------------------------------------------------------------------
    def _headers(self) -> dict:
        h = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.cfg.api_key:
            h["Authorization"] = f"Bearer {self.cfg.api_key}"
        return h

    def _messages(self, messages: Iterable[ChatMessage]) -> list[dict]:
        msgs = [{"role": m.role, "content": m.content} for m in messages]
        if self.settings.llm_system_role_supported:
            return msgs
        # Models without a system role: fold the system prompt into the first user turn.
        system = "\n\n".join(m["content"] for m in msgs if m["role"] == "system")
        rest = [m for m in msgs if m["role"] != "system"]
        for m in rest:
            if m["role"] == "user":
                m["content"] = f"{system}\n\n{m['content']}"
                break
        return rest

    def _payload(self, messages: Iterable[ChatMessage], stream: bool, max_tokens: int | None,
                 temperature: float | None, response_format: dict | None = None) -> dict:
        body: dict = {
            "model": self.cfg.model,
            "messages": self._messages(messages),
            "max_tokens": max_tokens or self.settings.llm_max_tokens,
            "temperature": self.settings.llm_temperature if temperature is None else temperature,
            "top_p": 0.9,
            "stream": stream,
        }
        if "nemotron" in self.cfg.model.lower():
            body["chat_template_kwargs"] = {"enable_thinking": self.settings.llm_enable_thinking}
        if response_format:
            body["response_format"] = response_format
        return body

    @property
    def _url(self) -> str:
        return self.cfg.base_url.rstrip("/") + "/chat/completions"

    # -- non-streaming (evaluation, judge, summaries) ------------------------------------------------
    def complete(self, messages: list[ChatMessage], max_tokens: int | None = None,
                 temperature: float | None = None, response_format: dict | None = None) -> CompletionResult:
        payload = self._payload(messages, False, max_tokens, temperature, response_format)

        def call() -> CompletionResult:
            with httpx.Client(timeout=self._timeout, transport=self._transport) as client:
                resp = client.post(self._url, json=payload, headers=self._headers())
            if resp.status_code != 200:
                raise classify_http_error(resp, self.name)
            try:
                data = resp.json()
                choice = data["choices"][0]
                text = choice["message"].get("content") or ""
            except (ValueError, KeyError, IndexError, TypeError) as exc:
                raise ProviderError("bad_response", f"{self.name} returned a malformed completion.") from exc
            return CompletionResult(text=text, model=data.get("model", self.cfg.model), provider=self.label,
                                    finish_reason=choice.get("finish_reason"), usage=data.get("usage") or {})

        return with_retries(call, self.name, self.retry)

    # -- streaming (chat UI) ------------------------------------------------------------------------
    async def stream(self, messages: list[ChatMessage], max_tokens: int | None = None,
                     temperature: float | None = None) -> AsyncIterator[StreamEvent]:
        payload = self._payload(messages, True, max_tokens, temperature)
        started = False
        for attempt in range(1, self.retry.max_attempts + 1):
            try:
                async with httpx.AsyncClient(timeout=self._timeout, transport=self._async_transport) as client:
                    async with client.stream("POST", self._url, json=payload, headers=self._headers()) as resp:
                        if resp.status_code != 200:
                            await resp.aread()
                            raise classify_http_error(resp, self.name)
                        got_content = False
                        malformed = 0
                        async for line in resp.aiter_lines():
                            line = line.strip()
                            if not line.startswith("data:"):
                                continue
                            data = line[5:].strip()
                            if data == "[DONE]":
                                break
                            try:
                                obj = json.loads(data)
                                choice = (obj.get("choices") or [{}])[0]
                                delta = choice.get("delta") or {}
                            except (ValueError, AttributeError, IndexError):
                                malformed += 1
                                if malformed > 20:
                                    raise ProviderError("bad_response", f"{self.name} stream is malformed.")
                                continue
                            if delta.get("reasoning_content"):
                                yield StreamEvent("reasoning", delta["reasoning_content"])
                            if delta.get("content"):
                                started = got_content = True
                                yield StreamEvent("token", delta["content"])
                            if choice.get("finish_reason"):
                                yield StreamEvent("finish", choice["finish_reason"])
                        if not got_content:
                            raise ProviderError("bad_response", f"{self.name} returned an empty answer.")
                        return
            except Exception as exc:  # noqa: BLE001
                err = classify_exception(exc, self.name)
                # Once tokens reached the user we cannot transparently retry (it would duplicate text).
                if started or not err.retryable or attempt == self.retry.max_attempts:
                    raise err from exc
                wait = self.retry.delay(attempt, err)
                logger.warning("%s stream: %s (attempt %d), retrying in %.1fs", self.name, err.kind, attempt, wait)
                await asyncio.sleep(wait)


class FallbackChatProvider:
    """Primary model with a fallback model/provider. Fallback is used when the primary fails before the
    first token (after its own bounded retries), or while the primary's circuit breaker is open."""

    def __init__(self, primary: OpenAICompatibleChatProvider, fallback: OpenAICompatibleChatProvider | None,
                 breaker: CircuitBreaker | None = None):
        self.primary = primary
        self.fallback = fallback
        self.breaker = breaker or CircuitBreaker()
        self.model = primary.model
        self.hosted = primary.hosted or bool(fallback and fallback.hosted)

    def _chain(self) -> list[tuple[OpenAICompatibleChatProvider, bool]]:
        chain = []
        if self.breaker.allow():
            chain.append((self.primary, False))
        if self.fallback:
            chain.append((self.fallback, True))
        return chain or [(self.primary, False)]

    async def stream(self, messages: list[ChatMessage], **kw) -> AsyncIterator[StreamEvent]:
        errors: list[ProviderError] = []
        for provider, is_fallback in self._chain():
            started = False
            try:
                async for ev in provider.stream(messages, **kw):
                    if not started:
                        started = True
                        yield StreamEvent("provider", {"model": provider.model, "fallback": is_fallback,
                                                        "hosted": provider.hosted})
                    yield ev
                if not is_fallback:
                    self.breaker.record_success()
                return
            except ProviderError as err:
                if not is_fallback:
                    self.breaker.record_failure()
                if started:
                    raise
                logger.warning("LLM %s (%s) failed: %s", provider.label, provider.model, err.kind)
                errors.append(err)
        raise errors[0] if errors else ProviderError("unavailable", "No LLM provider available.")

    def complete(self, messages: list[ChatMessage], **kw) -> CompletionResult:
        errors: list[ProviderError] = []
        for provider, is_fallback in self._chain():
            try:
                result = provider.complete(messages, **kw)
                result.used_fallback = is_fallback
                if not is_fallback:
                    self.breaker.record_success()
                return result
            except ProviderError as err:
                if not is_fallback:
                    self.breaker.record_failure()
                errors.append(err)
        raise errors[0] if errors else ProviderError("unavailable", "No LLM provider available.")


def build_chat_provider(settings: Settings, model_override: str | None = None) -> FallbackChatProvider:
    if settings.llm is None:
        raise ProviderError("config", "No LLM configured (set LLM_MODEL / LLM_API_BASE_URL).")
    cfg = settings.llm
    if model_override:
        cfg = ChatModelConfig(cfg.base_url, model_override, cfg.api_key)
    if cfg.hosted and not cfg.api_key:
        raise ProviderError("config", "LLM API key is missing (set NVIDIA_API_KEY).")
    primary = OpenAICompatibleChatProvider(cfg, settings, label="primary")
    fallback = None
    fb = settings.llm_fallback
    if fb and fb.model and fb.model != cfg.model:
        try:
            fallback = OpenAICompatibleChatProvider(fb, settings, label="fallback")
        except ProviderError as err:  # e.g. hosted fallback while hosted inference is disabled
            logger.warning("LLM fallback disabled: %s", err.message)
    return FallbackChatProvider(primary, fallback)


def build_chat_provider_from_env(model_override: str | None = None) -> FallbackChatProvider:
    return build_chat_provider(Settings.from_env(), model_override)
