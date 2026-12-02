"""Engine HTTP API: auth, SSE chat contract, grounding, file access and analysis endpoints."""
import json

import pytest
from fastapi.testclient import TestClient

import main
from config import ChatModelConfig, Settings
from conftest import FakeEmbedder
from indexing.pipeline import index_repository
from providers.base import ProviderError
from providers.llm import StreamEvent
from retrieval.retriever import HybridRetriever

KEY = "test-engine-key"


class FakeChat:
    def __init__(self, reply="Logins are checked by `validatePassword` [S1]. Sessions use [S9].", error=None):
        self.reply, self.error, self.calls = reply, error, []
        self.primary = self

    async def stream(self, messages, **kw):
        self.calls.append(messages)
        if self.error:
            raise self.error
        yield StreamEvent("provider", {"model": "fake", "fallback": False, "hosted": False})
        for i in range(0, len(self.reply), 7):
            yield StreamEvent("token", self.reply[i:i + 7])


@pytest.fixture
def client(sample_repo, tmp_path, vstore):
    settings = Settings(data_dir=tmp_path / "data", engine_api_key=KEY, top_k=4,
                        llm=ChatModelConfig("https://integrate.api.nvidia.com/v1", "m", "nvapi-SUPERSECRETVALUE123456"))
    eng = main.Engine.__new__(main.Engine)
    main.Engine.__init__(eng, settings, vstore=vstore)
    eng.embedder, eng.reranker, eng.chat = FakeEmbedder(), None, FakeChat()
    eng.retriever = HybridRetriever(settings, eng.store, vstore, eng.embedder, None)
    eng.errors = {}
    index_repository("repo1", sample_repo, embedder=eng.embedder, vstore=vstore, store=eng.store)
    main.ENGINE = eng
    with TestClient(main.app) as c:
        c.eng = eng
        yield c
    main.ENGINE = None


H = {"X-Engine-Key": KEY}


def events(resp):
    return [json.loads(line[6:]) for line in resp.text.splitlines() if line.startswith("data: ")]


def test_requires_engine_key(client):
    assert client.post("/chat/query", json={"repo_id": "repo1", "question": "x"}).status_code == 401
    assert client.post("/chat/query", headers={"X-Engine-Key": "wrong"}, json={"repo_id": "repo1", "question": "x"}).status_code == 401
    assert client.get("/repos/repo1/architecture").status_code == 401


def test_health_never_exposes_secrets(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert "SUPERSECRET" not in r.text and "nvapi-" not in r.text
    body = r.json()
    assert body["providers"]["llm"]["key_configured"] is True


def test_chat_stream_contract_and_backend_validated_citations(client):
    r = client.post("/chat/query", headers=H, json={"repo_id": "repo1", "question": "How is the password validated?"})
    assert r.status_code == 200
    evs = events(r)
    types = [e["type"] for e in evs]
    assert types[0] == "retrieval" and types[1] == "citations" and types[-2:] == ["validation", "done"]
    cits = evs[1]["citations"]
    assert cits and all({"file_path", "start_line", "end_line", "symbol_name", "raw_code_content"} <= set(c) for c in cits)
    val = evs[-2]
    assert val["cited"] == [1] and val["invalid_markers"] == ["S9"]          # S9 does not exist
    assert [c["cited"] for c in val["citations"]][0] is True
    # every citation the backend emits points at real indexed lines
    manifest = client.eng.store.load_manifest("repo1")
    for c in val["citations"]:
        assert c["file_path"] in manifest["files"] and 1 <= c["start_line"] <= c["end_line"] <= manifest["files"][c["file_path"]]["lines"]
    # the repository text went to the model as data inside <source> blocks
    user_msg = client.eng.chat.calls[0][-1].content
    assert user_msg.startswith("SOURCES:") and '<source id="S1"' in user_msg


def test_no_matching_context_abstains_without_calling_llm(client, monkeypatch):
    monkeypatch.setattr(client.eng.retriever, "retrieve",
                        lambda *a, **k: type("R", (), {"ranked": [], "context": [], "top_score": None, "debug": {}})())
    r = client.post("/chat/query", headers=H, json={"repo_id": "repo1", "question": "Where are GraphQL resolvers?"})
    evs = events(r)
    assert any(e["type"] == "token" and e["token"].startswith("INSUFFICIENT_CONTEXT") for e in evs)
    assert next(e for e in evs if e["type"] == "validation")["abstained"] is True
    assert client.eng.chat.calls == []


def test_llm_failure_is_reported_as_error_event(client):
    client.eng.chat = FakeChat(error=ProviderError("rate_limited", "NVIDIA NIM rate limit reached. Try again shortly."))
    evs = events(client.post("/chat/query", headers=H, json={"repo_id": "repo1", "question": "login?"}))
    assert evs[-1] == {"type": "error", "error": "NVIDIA NIM rate limit reached. Try again shortly."}


def test_input_limits_and_unknown_repos(client):
    assert client.post("/chat/query", headers=H, json={"repo_id": "repo1", "question": "x" * 5000}).status_code == 413
    assert client.post("/chat/query", headers=H, json={"repo_id": "nope", "question": "x"}).status_code == 404
    assert client.post("/chat/query", headers=H, json={"repo_id": "../etc", "question": "x"}).status_code == 400


def test_file_endpoint_only_serves_indexed_files(client):
    ok = client.get("/repos/repo1/file", headers=H, params={"path": "backend/server.js", "start": 2, "end": 3})
    assert ok.status_code == 200 and ok.json()["lines"][0].startswith("const User")
    for bad in ["../../../.env", ".env", "config/deploy.pem", "backend/../.env", "C:/Windows/win.ini", "/etc/passwd"]:
        assert client.get("/repos/repo1/file", headers=H, params={"path": bad}).status_code == 404, bad


def test_architecture_symbols_and_impact_endpoints(client):
    g = client.get("/repos/repo1/architecture", headers=H).json()["graph"]
    assert g["stats"]["routes"] == 2 and g["modules"]
    syms = client.get("/repos/repo1/symbols", headers=H, params={"q": "settle"}).json()["results"]
    assert syms[0]["value"] == "settle_payment"
    imp = client.post("/repos/repo1/impact", headers=H, json={"kind": "route", "target": "POST /api/login"}).json()
    assert imp["routes"][0]["consumers"][0]["path"] == "frontend/src/api.js"
    assert client.post("/repos/repo1/impact", headers=H, json={"kind": "symbol", "target": "nope"}).status_code == 404


@pytest.mark.parametrize("url", [
    "http://169.254.169.254/latest/meta-data", "https://github.com.evil.com/a/b", "https://user:pw@github.com/a/b",
    "https://github.com:8443/a/b", "file:///etc/passwd", "https://gitlab.com/a/b", "https://github.com/a/b/tree/../../x",
])
def test_index_rejects_non_github_urls(client, url):
    r = client.post("/index-repo", headers=H, json={"repo_url": url, "repo_id": "r2"})
    assert r.status_code == 400


def test_delete_repo_removes_index(client):
    assert client.delete("/repos/repo1", headers=H).json()["deleted"] is True
    assert client.get("/repos/repo1/architecture", headers=H).status_code == 404


def test_progress_reporting_never_blocks_indexing(monkeypatch):
    import time as _t
    posted = []

    def slow_post(url, json=None, headers=None, timeout=None):
        _t.sleep(0.3)
        posted.append(json)
        return type("R", (), {"raise_for_status": lambda self: None})()
    monkeypatch.setattr(main.requests, "post", slow_post)
    rep = main._Reporter("repo1", Settings(engine_api_key=KEY))
    t = _t.perf_counter()
    for i in range(20):
        rep.progress("embedding" if i % 2 else "parsing", i, 20, "x")   # phase changes are never throttled
    assert _t.perf_counter() - t < 0.1                                   # indexing thread did not wait on HTTP
    rep.close()
    rep.post({"status": "READY"}, final=True)
    _t.sleep(0.4)
    assert posted[-1] == {"status": "READY"}                             # nothing arrives after the final status
