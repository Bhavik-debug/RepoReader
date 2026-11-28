"""NVIDIA provider integration (mocked HTTP; no live calls in the unit suite)."""
import asyncio
import json

import httpx
import pytest

import providers.base as base
from config import ChatModelConfig, Settings
from providers.base import CircuitBreaker, HostedInferenceBlocked, ProviderError, RetryPolicy, with_retries
from providers.embeddings import NvidiaEmbeddingProvider
from providers.llm import ChatMessage, FallbackChatProvider, OpenAICompatibleChatProvider
from providers.rerank import FallbackReranker, NvidiaReranker

NV = "https://integrate.api.nvidia.com/v1"


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    monkeypatch.setattr(base.time, "sleep", lambda s: None)

    async def fast(_s):
        return None
    monkeypatch.setattr("providers.llm.asyncio.sleep", fast)


def S(**kw) -> Settings:
    return Settings(allow_hosted_inference=True, llm_max_retries=2, **kw)


def completion(text="hello", model="nvidia/nemotron-3.5-super-vl-120b-a12b"):
    return {"id": "x", "model": model, "choices": [{"index": 0, "message": {"role": "assistant", "content": text},
                                                    "finish_reason": "stop"}], "usage": {"total_tokens": 3}}


def chat(handler, model="nvidia/nemotron-3.5-super-vl-120b-a12b", label="primary", **kw):
    cfg = ChatModelConfig(NV, model, "nvapi-test")
    return OpenAICompatibleChatProvider(cfg, S(**kw), label=label, transport=httpx.MockTransport(handler),
                                        async_transport=httpx.MockTransport(handler))


def test_chat_success_and_request_format():
    seen = {}

    def handler(req: httpx.Request):
        seen["url"] = str(req.url)
        seen["auth"] = req.headers["authorization"]
        seen["body"] = json.loads(req.content)
        return httpx.Response(200, json=completion("ready"))
    res = chat(handler).complete([ChatMessage("system", "sys"), ChatMessage("user", "hi")])
    assert res.text == "ready" and res.provider == "primary"
    assert seen["url"] == f"{NV}/chat/completions" and seen["auth"] == "Bearer nvapi-test"
    assert seen["body"]["model"] == "nvidia/nemotron-3.5-super-vl-120b-a12b"
    assert seen["body"]["chat_template_kwargs"] == {"enable_thinking": False}
    assert seen["body"]["messages"][0]["role"] == "system"


def test_rate_limit_is_retried_with_retry_after_then_succeeds():
    calls = []

    def handler(req):
        calls.append(1)
        if len(calls) < 3:
            return httpx.Response(429, headers={"retry-after": "1"}, json={"error": "slow down"})
        return httpx.Response(200, json=completion())
    assert chat(handler).complete([ChatMessage("user", "hi")]).text == "hello"
    assert len(calls) == 3


def test_retries_are_bounded():
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(503)
    with pytest.raises(ProviderError) as e:
        chat(handler).complete([ChatMessage("user", "hi")])
    assert e.value.kind == "unavailable" and len(calls) == 3  # 1 + llm_max_retries


def test_auth_errors_are_not_retried_and_do_not_leak_body():
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(401, json={"detail": "key nvapi-test invalid"})
    with pytest.raises(ProviderError) as e:
        chat(handler).complete([ChatMessage("user", "hi")])
    assert e.value.kind == "auth" and len(calls) == 1 and "nvapi-test" not in e.value.message


def test_timeout_is_classified_and_retried():
    calls = []

    def handler(req):
        calls.append(1)
        raise httpx.ReadTimeout("slow", request=req)
    with pytest.raises(ProviderError) as e:
        chat(handler).complete([ChatMessage("user", "hi")])
    assert e.value.kind == "timeout" and len(calls) == 3


def test_malformed_response_is_rejected():
    with pytest.raises(ProviderError) as e:
        chat(lambda r: httpx.Response(200, json={"unexpected": True})).complete([ChatMessage("user", "hi")])
    assert e.value.kind == "bad_response"


def test_fallback_model_used_when_primary_fails():
    primary = chat(lambda r: httpx.Response(503))
    fallback = chat(lambda r: httpx.Response(200, json=completion("from fallback", "nvidia/nemotron-3.5-lightning-30b-a3b")),
                    model="nvidia/nemotron-3.5-lightning-30b-a3b", label="fallback")
    res = FallbackChatProvider(primary, fallback).complete([ChatMessage("user", "hi")])
    assert res.text == "from fallback" and res.used_fallback


def _sse(*chunks, done=True):
    body = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + ("data: [DONE]\n\n" if done else "")
    return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=body.encode())


def _collect(provider, messages):
    async def run():
        return [ev async for ev in provider.stream(messages)]
    return asyncio.run(run())


def test_streaming_parses_tokens_skips_malformed_lines():
    def handler(req):
        body = (b'data: {"choices":[{"delta":{"content":"Hel"}}]}\n\n'
                b"data: {not json}\n\n"
                b'data: {"choices":[{"delta":{"content":"lo"},"finish_reason":"stop"}]}\n\ndata: [DONE]\n\n')
        return httpx.Response(200, content=body)
    events = _collect(chat(handler), [ChatMessage("user", "hi")])
    assert "".join(e.data for e in events if e.type == "token") == "Hello"
    assert any(e.type == "finish" for e in events)


def test_stream_falls_back_before_first_token_and_reports_provider():
    primary = chat(lambda r: httpx.Response(429))
    fallback = chat(lambda r: _sse({"choices": [{"delta": {"content": "ok"}}]}),
                    model="nvidia/nemotron-3.5-lightning-30b-a3b", label="fallback")
    events = _collect(FallbackChatProvider(primary, fallback), [ChatMessage("user", "hi")])
    assert events[0].type == "provider" and events[0].data["fallback"] is True
    assert [e.data for e in events if e.type == "token"] == ["ok"]


def test_empty_stream_is_an_error():
    with pytest.raises(ProviderError) as e:
        _collect(chat(lambda r: _sse()), [ChatMessage("user", "hi")])
    assert e.value.kind == "bad_response"


def test_hosted_inference_blocked_unless_enabled():
    cfg = ChatModelConfig(NV, "nvidia/x", "nvapi-test")
    with pytest.raises(HostedInferenceBlocked):
        OpenAICompatibleChatProvider(cfg, Settings(allow_hosted_inference=False))
    with pytest.raises(HostedInferenceBlocked):
        NvidiaEmbeddingProvider("nvidia/nemotron-3.5-embed-1b", NV, "k", Settings(allow_hosted_inference=False))
    # a local endpoint (e.g. Ollama) is fine without the opt-in
    OpenAICompatibleChatProvider(ChatModelConfig("http://localhost:11434/v1", "qwen", ""), Settings())


def test_nvidia_embeddings_use_passage_and_query_input_types():
    seen = []

    def handler(req):
        body = json.loads(req.content)
        seen.append(body)
        return httpx.Response(200, json={"data": [{"index": i, "embedding": [0.1, 0.2, float(i)]}
                                                  for i in range(len(body["input"]))]})
    emb = NvidiaEmbeddingProvider("nvidia/nemotron-3.5-embed-1b", NV, "k", S(), batch_size=2,
                                  transport=httpx.MockTransport(handler))
    vecs = emb.embed_passages(["a", "b", "c"])
    q = emb.embed_query("question")
    assert len(vecs) == 3 and len(q) == 3
    assert [b["input_type"] for b in seen] == ["passage", "passage", "query"]
    assert seen[0]["model"] == "nvidia/nemotron-3.5-embed-1b" and len(seen[0]["input"]) == 2
    assert emb.version.startswith("nvidia-")


def test_nvidia_embeddings_wrong_vector_count_is_rejected():
    emb = NvidiaEmbeddingProvider("m", NV, "k", S(), transport=httpx.MockTransport(
        lambda r: httpx.Response(200, json={"data": [{"index": 0, "embedding": [1.0]}]})))
    with pytest.raises(ProviderError):
        emb.embed_passages(["a", "b"])


def test_nvidia_rerank_maps_rankings_back_to_input_order():
    seen = {}

    def handler(req):
        seen.update(json.loads(req.content))
        return httpx.Response(200, json={"rankings": [{"index": 1, "logit": 2.5}, {"index": 0, "logit": -1.0}]})
    rr = NvidiaReranker("nvidia/nemotron-3.5-rerank-8b", "https://ai.api.nvidia.com/v1/retrieval/nvidia/nemotron-3.5-rerank-8b/reranking",
                        "k", S(), transport=httpx.MockTransport(handler))
    assert rr.score("q", ["p0", "p1"]) == [-1.0, 2.5]
    assert seen["query"] == {"text": "q"} and seen["passages"] == [{"text": "p0"}, {"text": "p1"}]


def test_rerank_falls_back_to_local_model():
    class Local:
        name = "local:x"

        def score(self, q, p):
            return [1.0] * len(p)
    bad = NvidiaReranker("m", "https://ai.api.nvidia.com/x", "k", S(), transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    fb = FallbackReranker(bad, Local())
    assert fb.score("q", ["a", "b"]) == [1.0, 1.0] and fb.last_used == "local:x"


def test_circuit_breaker_opens_and_half_opens():
    t = [0.0]
    cb = CircuitBreaker(threshold=2, cooldown_s=10, clock=lambda: t[0])
    cb.record_failure()
    assert cb.allow()
    cb.record_failure()
    assert not cb.allow()
    t[0] = 11
    assert cb.allow()


def test_with_retries_policy_never_unbounded():
    n = []

    def fail():
        n.append(1)
        raise httpx.ConnectError("x")
    with pytest.raises(ProviderError):
        with_retries(fail, "p", RetryPolicy(max_attempts=4), sleep=lambda s: None)
    assert len(n) == 4


def test_content_screening_rejection_is_isolated_not_fatal():
    """NVIDIA rejects a whole batch with 422 if one input is flagged: bisect and drop only that input."""
    def handler(req):
        body = json.loads(req.content)
        if any("FLAGGED" in t for t in body["input"]):
            return httpx.Response(422, json={"error": {"message": "input rejected by content safety screening"}})
        return httpx.Response(200, json={"data": [{"index": i, "embedding": [1.0, 0.0]} for i in range(len(body["input"]))]})
    emb = NvidiaEmbeddingProvider("m", NV, "k", S(), batch_size=8, transport=httpx.MockTransport(handler))
    texts = [f"chunk {i}" for i in range(10)]
    texts[5] = "FLAGGED text"
    out = emb.embed_passages(texts)
    assert len(out) == 10 and out[5] is None and all(v == [1.0, 0.0] for i, v in enumerate(out) if i != 5)


def test_content_screening_rejection_is_classified():
    def handler(req):
        return httpx.Response(422, json={"error": {"message": "input rejected by content safety screening"}})
    rr = NvidiaReranker("m", "https://ai.api.nvidia.com/x", "k", S(), transport=httpx.MockTransport(handler))
    with pytest.raises(ProviderError) as e:
        rr.score("q", ["p"])
    assert e.value.kind == "content_filtered" and "content safety" in e.value.message
