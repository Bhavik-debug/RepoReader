"""Architecture graph and impact analysis."""
import pytest

from conftest import FakeEmbedder
from indexing.graph import _route_match, impact_analysis
from indexing.pipeline import index_repository


@pytest.fixture
def graph(sample_repo, store, vstore):
    index_repository("repo1", sample_repo, embedder=FakeEmbedder(), vstore=vstore, store=store)
    manifest = store.load_manifest("repo1")
    return store.load_graph("repo1"), (lambda p: store.read_source("repo1", p, manifest))


def test_route_matching():
    assert _route_match("/api/chats/:sessionId/query", "/api/chats/{}/query")
    assert _route_match("/chat/query", "{}/chat/query")
    assert _route_match("/items/{item_id}", "http://localhost:8000/items/{}")
    assert not _route_match("/api/login", "/api/logout")
    assert not _route_match("/api/items", "/api/items/{}")


def test_graph_resolves_imports_and_api_links(graph):
    g, _ = graph
    edges = {(e["source"], e["target"], e["kind"]) for e in g["edges"]}
    assert ("backend/server.js", "backend/models/User.js", "import") in edges
    assert ("engine/payments.py", "engine/ledger.py", "import") in edges          # absolute python import
    assert ("tests/test_payments.py", "engine/payments.py", "import") in edges
    assert ("frontend/src/api.js", "backend/server.js", "api") in edges            # fetch -> express route
    files = {n["path"]: n for n in g["files"]}
    assert files["backend/server.js"]["entry_point"] == "app.listen"
    assert files["tests/test_payments.py"]["is_test"]
    assert all(e["confidence"] in ("static", "pattern") for e in g["edges"])


def test_impact_of_file_change(graph):
    g, read = graph
    res = impact_analysis(g, read, "file", "engine/ledger.py")
    direct = {d["path"] for d in res["direct"]}
    assert "engine/payments.py" in direct
    assert "tests/test_payments.py" in {d["path"] for d in res["inferred"]}  # 2 hops
    assert res["limitations"]


def test_impact_of_symbol_change_distinguishes_static_and_name_match(graph):
    g, read = graph
    res = impact_analysis(g, read, "symbol", "SettlementService")
    by_path = {d["path"]: d for d in res["direct"] + res["inferred"]}
    assert by_path["tests/test_payments.py"]["confidence"] == "static"   # imports the defining file
    assert res["tests"] == ["tests/test_payments.py"]
    assert res["definition"]["path"] == "engine/payments.py"


def test_impact_of_route_lists_api_consumers_and_models(graph):
    g, read = graph
    res = impact_analysis(g, read, "route", "POST /api/login")
    consumers = res["routes"][0]["consumers"]
    assert consumers and consumers[0]["path"] == "frontend/src/api.js"
    assert any(m["name"] == "User" for m in res["models"])


def test_unknown_targets_raise(graph):
    g, read = graph
    with pytest.raises(KeyError):
        impact_analysis(g, read, "symbol", "doesNotExist")
    with pytest.raises(KeyError):
        impact_analysis(g, read, "file", "nope.py")


def test_symbol_impact_includes_indirect_importers(graph):
    g, read = graph
    res = impact_analysis(g, read, "symbol", "record_entry")
    inferred = {d["path"]: d for d in res["inferred"]}
    direct = {d["path"] for d in res["direct"]}
    assert "engine/payments.py" in direct                      # imports + names it
    assert all("indirectly" in d["relationship"] for p, d in inferred.items() if p not in direct)
