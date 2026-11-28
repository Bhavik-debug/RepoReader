"""Incremental indexing performance guarantees and failure recovery."""
import json
import threading
import time

import httpx
import pytest

import indexing.pipeline as pipeline
from conftest import FakeEmbedder
from config import Settings
from indexing.pipeline import index_repository
from providers.embeddings import NvidiaEmbeddingProvider


class SpyStore:
    """Counts vector-store writes made by a sync."""

    def __init__(self, vstore):
        self.v = vstore
        self.upserted = 0

    def __getattr__(self, name):
        return getattr(self.v, name)

    def upsert(self, name, payloads, vectors):
        self.upserted += len(payloads)
        return self.v.upsert(name, payloads, vectors)


def _consistent(store, vstore, repo_id="r"):
    m = store.load_manifest(repo_id)
    cat = store.load_chunks(repo_id)
    ids = [c["chunk_id"] for c in cat]
    assert len(ids) == len(set(ids)), "duplicate chunks in catalog"
    assert vstore.count(m["collection"]) == len(cat), "Qdrant points != catalog (stale or missing vectors)"
    assert {c["file_path"] for c in cat} <= set(m["files"]), "catalog references removed files"
    return m, cat


def test_unchanged_sync_does_no_redaction_parsing_embedding_or_upserts(sample_repo, store, vstore, monkeypatch):
    emb = FakeEmbedder()
    index_repository("r", sample_repo, embedder=emb, vstore=vstore, store=store)
    calls = {"redact": 0, "parse": 0}
    real_redact, real_parse = pipeline.redact, pipeline.parse_file
    monkeypatch.setattr(pipeline, "redact", lambda t: calls.__setitem__("redact", calls["redact"] + 1) or real_redact(t))
    monkeypatch.setattr(pipeline, "parse_file", lambda p, t: calls.__setitem__("parse", calls["parse"] + 1) or real_parse(p, t))
    spy = SpyStore(vstore)
    emb.passages_embedded = 0
    st = index_repository("r", sample_repo, embedder=emb, vstore=spy, store=store)
    assert st.mode == "incremental" and st.files_unchanged == st.files_indexed
    assert calls == {"redact": 0, "parse": 0}
    assert emb.passages_embedded == 0 and spy.upserted == 0
    assert st.perf["counts"]["embed_requests"] == 0
    _consistent(store, vstore)


def test_small_edit_reuses_vectors_of_unchanged_chunks(tmp_path, store, vstore):
    root = tmp_path / "repo"
    root.mkdir()
    funcs = "\n\n".join(f"def f{i}(x):\n    '''doc {i}'''\n" + "    y = x + 1\n" * 25 + "    return y" for i in range(8))
    (root / "big.py").write_text(funcs + "\n")
    emb = FakeEmbedder()
    first = index_repository("r", root, embedder=emb, vstore=vstore, store=store)
    n_chunks = first.chunks_total
    # insert one line at the top: every function shifts down (new line numbers -> new point ids), text unchanged
    (root / "big.py").write_text("import os\n" + funcs + "\n")
    emb.passages_embedded = 0
    st = index_repository("r", root, embedder=emb, vstore=vstore, store=store)
    assert st.files_changed == 1
    assert st.chunks_vector_reused >= n_chunks - 1          # functions moved but their text did not change
    assert emb.passages_embedded <= 1                        # only the chunk containing the new import line
    _consistent(store, vstore)


def test_full_reindex_with_same_model_reuses_all_vectors(sample_repo, store, vstore):
    emb = FakeEmbedder()
    first = index_repository("r", sample_repo, embedder=emb, vstore=vstore, store=store)
    emb.passages_embedded = 0
    st = index_repository("r", sample_repo, embedder=emb, vstore=vstore, store=store, mode="full")
    assert st.mode == "full" and emb.passages_embedded == 0
    assert st.chunks_vector_reused == first.chunks_total
    _consistent(store, vstore)


def test_changed_deleted_added_and_renamed_files(sample_repo, store, vstore):
    emb = FakeEmbedder()
    index_repository("r", sample_repo, embedder=emb, vstore=vstore, store=store)
    (sample_repo / "engine/ledger.py").write_text("def record_entry(pid, amount):\n    return {'pid': pid}\n")
    (sample_repo / "frontend/src/api.js").rename(sample_repo / "frontend/src/client.js")   # rename
    (sample_repo / "tests/test_payments.py").unlink()                                       # delete
    st = index_repository("r", sample_repo, embedder=emb, vstore=vstore, store=store)
    m, cat = _consistent(store, vstore)
    paths = {c["file_path"] for c in cat}
    assert "frontend/src/api.js" not in paths and "frontend/src/client.js" in paths
    assert "tests/test_payments.py" not in paths and "tests/test_payments.py" not in m["files"]
    assert (st.files_added, st.files_changed, st.files_removed) == (1, 1, 2)
    with pytest.raises(FileNotFoundError):
        store.read_source("r", "frontend/src/api.js")


def test_interrupted_sync_keeps_old_index_and_recovers(sample_repo, store, vstore, monkeypatch):
    emb = FakeEmbedder()
    index_repository("r", sample_repo, embedder=emb, vstore=vstore, store=store)
    before = store.load_manifest("r")
    old_ledger = store.read_source("r", "engine/ledger.py")
    (sample_repo / "engine/ledger.py").write_text("def record_entry(pid, amount):\n    return None  # v2\n")

    real = store.save_chunks
    monkeypatch.setattr(store, "save_chunks", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("disk full")))
    with pytest.raises(RuntimeError):
        index_repository("r", sample_repo, embedder=emb, vstore=vstore, store=store)
    # nothing was committed: same manifest, live source is the old version
    assert store.load_manifest("r")["indexed_at"] == before["indexed_at"]
    assert store.read_source("r", "engine/ledger.py") == old_ledger

    monkeypatch.setattr(store, "save_chunks", real)
    st = index_repository("r", sample_repo, embedder=emb, vstore=vstore, store=store)  # retry
    assert st.files_changed == 1
    assert "v2" in store.read_source("r", "engine/ledger.py")
    _consistent(store, vstore)   # no orphans from the interrupted run


def test_orphan_points_from_crashed_runs_are_removed(sample_repo, store, vstore):
    emb = FakeEmbedder()
    index_repository("r", sample_repo, embedder=emb, vstore=vstore, store=store)
    m = store.load_manifest("r")
    orphan = {**store.load_chunks("r")[0], "chunk_id": "00000000-0000-0000-0000-000000000001"}
    vstore.upsert(m["collection"], [orphan], [emb.embed_query("orphan")])
    index_repository("r", sample_repo, embedder=emb, vstore=vstore, store=store, mode="full")
    _consistent(store, vstore)


def test_parser_crash_on_one_file_is_isolated(sample_repo, store, vstore, monkeypatch):
    real = pipeline.parse_file

    def flaky(path, text):
        if path.endswith("ledger.py"):
            raise RecursionError("pathological file")
        return real(path, text)
    monkeypatch.setattr(pipeline, "parse_file", flaky)
    st = index_repository("r", sample_repo, embedder=FakeEmbedder(), vstore=vstore, store=store)
    assert st.files_failed == 1
    _, cat = _consistent(store, vstore)
    assert any(c["file_path"] == "engine/ledger.py" for c in cat)   # still indexed (line-window fallback)


def test_progress_reports_stage_elapsed_and_eta(tmp_path, store, vstore):
    root = tmp_path / "repo"
    root.mkdir()
    for i in range(30):
        (root / f"m{i}.py").write_text(f"def f{i}():\n    return {i}\n")
    events = []
    index_repository("r", root, embedder=FakeEmbedder(), vstore=vstore, store=store, embed_batch=5,
                     progress=lambda phase, done, total, msg, **kw: events.append((phase, done, total, kw)))
    phases = [e[0] for e in events]
    assert phases[0] == "scanning" and phases[-1] == "done" and "embedding" in phases and "storing" in phases
    emb = [e for e in events if e[0] == "embedding"]
    assert emb[-1][1] == emb[-1][2] == 30                      # chunks done / total
    assert all("elapsed_s" in e[3] for e in events)
    assert any(e[3].get("eta_s") is not None for e in emb)     # ETA only once a rate is known


def test_perf_report_contains_only_timings_and_counts(sample_repo, store, vstore):
    st = index_repository("r", sample_repo, embedder=FakeEmbedder(), vstore=vstore, store=store)
    p = st.perf
    assert set(p) == {"total_s", "stages_s", "counts", "embed_batches", "peak_rss_mb"}
    assert {"discover", "read", "redact", "parse", "chunk", "embed", "vector_upsert", "manifest"} <= set(p["stages_s"])
    text = json.dumps(p)
    assert "sk_live" not in text and "settle_payment" not in text and "engine/" not in text


def test_nvidia_embeddings_run_concurrently_and_keep_order():
    active, peak, lock = [0], [0], threading.Lock()

    def handler(req):
        with lock:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        time.sleep(0.05)
        body = json.loads(req.content)
        with lock:
            active[0] -= 1
        return httpx.Response(200, json={"data": [{"index": i, "embedding": [float(t.split()[-1]), 0.0]}
                                                  for i, t in enumerate(body["input"])]})
    emb = NvidiaEmbeddingProvider("m", "https://integrate.api.nvidia.com/v1", "k", Settings(allow_hosted_inference=True),
                                  batch_size=4, transport=httpx.MockTransport(handler), concurrency=3)
    out = emb.embed_passages([f"chunk {i}" for i in range(20)])
    assert [v[0] for v in out] == [float(i) for i in range(20)]   # order preserved across parallel batches
    assert 1 < peak[0] <= 3                                       # parallel, but bounded
