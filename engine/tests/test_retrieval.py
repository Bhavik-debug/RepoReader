"""Hybrid retrieval, fusion, reranking and graceful degradation."""
import pytest

from conftest import FakeEmbedder
from indexing.pipeline import index_repository
from retrieval.fusion import reciprocal_rank_fusion, select_context
from retrieval.lexical import BM25Index, split_identifier, tokenize
from retrieval.retriever import HybridRetriever, retrieval_query


def test_tokenizer_keeps_identifiers_and_subwords():
    toks = tokenize("parseGithubUrl(url) and run_indexing_pipeline")
    assert {"parsegithuburl", "parse", "github", "url", "run_indexing_pipeline", "indexing", "pipeline"} <= set(toks)
    assert "and" not in toks
    assert split_identifier("HTTPServerError") == ["http", "server", "error"]


def test_rrf_combines_ranks():
    fused = reciprocal_rank_fusion([["a", "b", "c"], ["c", "a"]], k=60)
    order = [d for d, _ in fused]
    assert order[0] == "a"  # ranks 1 and 2
    assert set(order) == {"a", "b", "c"}
    assert fused[0][1] == pytest.approx(1 / 61 + 1 / 62)


def test_select_context_respects_caps_and_skips_contained_chunks():
    ranked = [
        {"file_path": "a.py", "start_line": 1, "end_line": 50, "raw_code_content": "x" * 100},
        {"file_path": "a.py", "start_line": 10, "end_line": 20, "raw_code_content": "x" * 50},   # contained
        {"file_path": "a.py", "start_line": 60, "end_line": 70, "raw_code_content": "x" * 50},
        {"file_path": "a.py", "start_line": 80, "end_line": 90, "raw_code_content": "x" * 50},   # per-file cap
        {"file_path": "b.py", "start_line": 1, "end_line": 5, "raw_code_content": "x" * 5000},  # over budget
        {"file_path": "c.py", "start_line": 1, "end_line": 5, "raw_code_content": "x" * 10},
    ]
    ctx = select_context(ranked, top_k=10, max_chars=1000, max_per_file=2)
    assert [(c["file_path"], c["start_line"]) for c in ctx] == [("a.py", 1), ("a.py", 60), ("c.py", 1)]


def test_bm25_exact_identifier_lookup():
    chunks = [
        {"chunk_id": "1", "file_path": "a/payments.py", "symbol_name": "settle_payment", "symbols": ["settle_payment"],
         "raw_code_content": "def settle_payment(): pass"},
        {"chunk_id": "2", "file_path": "a/other.py", "symbol_name": "helper", "symbols": ["helper"],
         "raw_code_content": "# calls settle_payment somewhere\nhelper()"},
    ]
    idx = BM25Index(chunks)
    assert idx.exact_matches("Which function is settle_payment?", 5)[0][0] == 0
    assert idx.search("settle payment", 5)[0][0] == 0
    # ordinary English words do not trigger exact matches
    assert idx.exact_matches("how does it help?", 5) == []


@pytest.fixture
def indexed(sample_repo, settings, store, vstore):
    emb = FakeEmbedder()
    index_repository("repo1", sample_repo, embedder=emb, vstore=vstore, store=store)
    return emb


def test_hybrid_retrieval_finds_symbol_by_name(indexed, settings, store, vstore):
    r = HybridRetriever(settings, store, vstore, indexed, reranker=None)
    res = r.retrieve("repo1", "Which function handles settle_payment?")
    assert res.context[0]["file_path"] == "engine/payments.py"
    assert res.debug["exact_hits"] >= 1 and res.debug["degraded"] == []


def test_degrades_to_lexical_when_query_embedding_fails(indexed, settings, store, vstore):
    broken = FakeEmbedder(fail_queries=True)
    r = HybridRetriever(settings, store, vstore, broken, reranker=None)
    res = r.retrieve("repo1", "How is a password validated?")
    assert "vector_search_unavailable" in res.debug["degraded"]
    assert any(c["file_path"] == "backend/models/User.js" for c in res.context)


class _ReverseReranker:
    name = "reverse"

    def score(self, q, passages):
        return [float(i) for i in range(len(passages))]  # last candidate becomes best


class _BrokenReranker:
    name = "broken"

    def score(self, q, passages):
        raise RuntimeError("down")


def test_reranker_reorders_bounded_candidate_set(indexed, settings, store, vstore):
    plain = HybridRetriever(settings, store, vstore, indexed, reranker=None).retrieve("repo1", "payment ledger entry")
    rr = HybridRetriever(settings, store, vstore, indexed, reranker=_ReverseReranker()).retrieve("repo1", "payment ledger entry")
    n = min(settings.rerank_candidates, len(plain.ranked))
    assert [c["chunk_id"] for c in rr.ranked[:n]] == [c["chunk_id"] for c in plain.ranked[:n]][::-1]
    assert all("rerank_score" not in c for c in rr.ranked[n:])  # only the bounded set is reranked


def test_reranker_failure_falls_back_to_fused_order(indexed, settings, store, vstore):
    res = HybridRetriever(settings, store, vstore, indexed, reranker=_BrokenReranker()).retrieve("repo1", "ledger")
    assert "rerank_unavailable" in res.debug["degraded"] and res.context


def test_followup_query_expansion():
    hist = [{"role": "user", "content": "How does settle_payment work?"}, {"role": "assistant", "content": "..."}]
    assert retrieval_query("What calls it?", hist).startswith("How does settle_payment work?")
    assert retrieval_query("Where is the login route defined in the backend server?", hist) == \
        "Where is the login route defined in the backend server?"


def test_cross_repo_isolation(sample_repo, tmp_path, settings, store, vstore):
    """Two repos in the same Qdrant: results for one never contain the other's chunks, even if a foreign
    point is (maliciously or by bug) present in the collection."""
    emb = FakeEmbedder()
    index_repository("userA_repo", sample_repo, embedder=emb, vstore=vstore, store=store)
    other = tmp_path / "other"
    (other / "src").mkdir(parents=True)
    (other / "src/secret_project.py").write_text("def settle_payment():\n    return 'other tenant code'\n")
    index_repository("userB_repo", other, embedder=emb, vstore=vstore, store=store)

    # inject a userB payload into userA's collection
    coll_a = store.load_manifest("userA_repo")["collection"]
    foreign = store.load_chunks("userB_repo")[0]
    vstore.upsert(coll_a, [foreign], [emb.embed_query(foreign["raw_code_content"])])

    r = HybridRetriever(settings, store, vstore, emb, reranker=None)
    res = r.retrieve("userA_repo", "settle_payment other tenant code")
    assert all(c["repo_id"] == "userA_repo" for c in res.ranked)
    assert all(c["file_path"] != "src/secret_project.py" for c in res.ranked)


def test_vectors_from_other_embedding_settings_are_never_compared(indexed, settings, store, vstore):
    other = FakeEmbedder(dim=128, model_id="different-settings")   # same dimension, different vector space
    res = HybridRetriever(settings, store, vstore, other, reranker=None).retrieve("repo1", "settle_payment ledger")
    assert "embedding_settings_changed_sync_required" in res.debug["degraded"]
    assert "vector_hits" not in res.debug and res.context        # lexical retrieval still answers
