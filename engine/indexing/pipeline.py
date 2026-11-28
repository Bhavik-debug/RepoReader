"""Index a repository checkout: filter -> fingerprint -> redact -> parse -> chunk -> embed (or reuse) -> store.

Where the time goes (measured, eval/reports/bench_baseline.md): embedding is 95-98% of a cold index on CPU;
download/extract/parse/chunk/Qdrant together are a few percent. So the pipeline is built to (1) never embed the
same text twice and (2) make the no-change sync nearly free:

- **File fingerprint**: SHA-256 of the raw file content + PIPELINE_VERSION. An unchanged file is not redacted,
  parsed, chunked, embedded or uploaded again; its chunks, parse output and stored vectors are reused as-is.
  (Modification times are never trusted: archives do not preserve them.)
- **Chunk-level vector reuse**: every chunk stores `emb_sha`, the hash of exactly the text that was embedded.
  When a file changes, chunks whose embedded text is unchanged (e.g. a function that merely moved down a few
  lines) reuse their existing vector; only genuinely new text is embedded. A full re-index with the same
  embedding model reuses vectors the same way.
- **Streaming**: files are processed one at a time; only changed files' redacted text is kept (staged on disk),
  so memory does not grow with repository size.

Consistency (an interrupted or failed sync never corrupts the existing index):
1. new/changed sources are written to a staging area, not over the live copies;
2. new points are upserted (deterministic ids) BEFORE stale ones are deleted, so the previous index stays
   queryable during a sync and a crash leaves at worst a few extra points;
3. staged sources, catalog, graph and finally the manifest are committed; the manifest is the commit point.
   If anything fails before it, the next run diffs against the old manifest and redoes the work; stale-point
   deletion uses "keep these ids" semantics, which also removes orphans from an interrupted earlier run.
"""
from __future__ import annotations

import hashlib
import logging
import os
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from pathlib import Path

from indexing.chunker import chunk_parsed_file
from indexing.file_filter import exclusion_reason, looks_minified
from indexing.graph import build_graph, read_package_json
from indexing.parsers import ParsedFile, detect_language, parse_file, parsed_from_dict
from indexing.perf import IndexTimer
from indexing.redact import redact
from indexing.store import RepoStore
from vector_db import QdrantManager, collection_name

logger = logging.getLogger("RepoReader.indexing")

# Bump when filtering, redaction, parsing or chunking change in a way that alters stored chunks/payloads.
# A different version forces every file to be re-processed (vectors are still reused where the text matches).
PIPELINE_VERSION = "2"
MAX_REPO_CHUNKS = int(os.getenv("MAX_REPO_CHUNKS", "60000"))

ProgressFn = Callable[..., None]


class IndexingError(Exception):
    """User-facing indexing failure."""


@dataclass
class IndexStats:
    mode: str = "full"
    embedding_version: str = ""
    files_seen: int = 0
    files_indexed: int = 0
    files_added: int = 0
    files_changed: int = 0
    files_unchanged: int = 0
    files_removed: int = 0
    files_failed: int = 0           # read/parse errors (indexed with the line-window fallback, or skipped)
    chunks_total: int = 0
    chunks_embedded: int = 0         # newly embedded by the model
    chunks_vector_reused: int = 0    # changed files' chunks whose vector was reused (text unchanged)
    chunks_without_vector: int = 0   # rejected by the embedding provider; still lexically searchable
    redactions: int = 0
    skipped: dict = field(default_factory=dict)
    parsers: dict = field(default_factory=dict)
    duration_s: float = 0.0
    perf: dict = field(default_factory=dict)


def _noop(*_a, **_k) -> None:
    return None


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="surrogatepass")).hexdigest()


def _line_count(text: str) -> int:
    return text.count("\n") + (0 if text.endswith("\n") or not text else 1)


def iter_candidate_files(root: Path, stats: IndexStats):
    """Yield (rel_path, abs_path) for files that pass the path/size/binary filters (no content read yet)."""
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        rel_dir = os.path.relpath(dirpath, root).replace("\\", "/")
        rel_dir = "" if rel_dir == "." else rel_dir
        dirnames[:] = sorted(d for d in dirnames if exclusion_reason(f"{rel_dir}/{d}/x".lstrip("/")) != "excluded_dir"
                             and not os.path.islink(os.path.join(dirpath, d)))
        for name in sorted(filenames):
            rel = f"{rel_dir}/{name}".lstrip("/")
            stats.files_seen += 1
            reason = exclusion_reason(rel, os.path.join(dirpath, name))
            if reason:
                stats.skipped[reason] = stats.skipped.get(reason, 0) + 1
                continue
            yield rel, os.path.join(dirpath, name)


def collect_files(root: Path, max_files: int, stats: IndexStats, timer: IndexTimer | None = None) -> dict[str, str]:
    """rel_path -> redacted text for every indexable file (used by tooling/evaluation, not by the pipeline)."""
    out: dict[str, str] = {}
    for rel, path in iter_candidate_files(root, stats):
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            continue
        if looks_minified(text):
            continue
        if len(out) >= max_files:
            raise IndexingError(f"Repository has more than {max_files} indexable files; refusing to index it.")
        red = redact(text)
        stats.redactions += red.total
        out[rel] = red.text
    return out


def index_repository(repo_id: str, root: Path, *, embedder, vstore: QdrantManager, store: RepoStore,
                     mode: str = "incremental", progress: ProgressFn = _noop, max_files: int = 20000,
                     embed_batch: int = 64, timer: IndexTimer | None = None) -> IndexStats:
    t0 = time.time()
    timer = timer or IndexTimer()
    stats = IndexStats(embedding_version=embedder.version)
    coll = collection_name(repo_id, embedder.version)

    old = store.load_manifest(repo_id)
    same_model = bool(old and old.get("embedding_version") == embedder.version and vstore.exists(coll))
    incremental = (mode == "incremental" and same_model and old.get("pipeline_version") == PIPELINE_VERSION)
    stats.mode = "incremental" if incremental else "full"
    old_files: dict = old.get("files", {}) if (old and incremental) else {}
    old_catalog: list[dict] = store.load_chunks(repo_id) if same_model else []
    old_parsed: dict = store.load_parsed(repo_id) if incremental else {}
    store.discard_staged_sources(repo_id)  # leftovers of an interrupted run

    # ---- 1. stream files: fingerprint, and only for new/changed files redact + parse + chunk ----------------
    progress("scanning", 0, 0, "Scanning repository files", elapsed_s=0)
    files: dict[str, dict] = {}           # manifest entries for every indexed file
    parsed_dicts: dict[str, dict] = {}
    todo: list[str] = []
    new_chunks = []
    t_scan = time.perf_counter()
    for rel, path in iter_candidate_files(root, stats):
        tr = time.perf_counter()
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                text = f.read()
        except OSError:
            stats.skipped["unreadable"] = stats.skipped.get("unreadable", 0) + 1
            stats.files_failed += 1
            continue
        timer.add("read", time.perf_counter() - tr)
        if looks_minified(text):
            stats.skipped["generated"] = stats.skipped.get("generated", 0) + 1
            continue
        if len(files) >= max_files:
            raise IndexingError(f"Repository has more than {max_files} indexable files; refusing to index it.")
        raw_sha = _sha(text)
        prev = old_files.get(rel)
        if prev and prev.get("raw_sha") == raw_sha and rel in old_parsed:
            files[rel] = prev                       # unchanged: nothing to redact, parse, chunk or embed
            parsed_dicts[rel] = old_parsed[rel]
            stats.redactions += prev.get("redactions", 0)
            continue
        with timer.stage("redact"):
            red = redact(text)
        stats.redactions += red.total
        rtext = red.text
        sha = _sha(rtext)
        if prev and prev.get("sha") == sha and rel in old_parsed:   # older manifest without raw_sha
            files[rel] = {**prev, "raw_sha": raw_sha, "redactions": red.total}
            parsed_dicts[rel] = old_parsed[rel]
            continue
        try:
            with timer.stage("parse"):
                pf = parse_file(rel, rtext)
        except Exception as exc:  # noqa: BLE001 - one bad file must not abort the repository
            logger.warning("Parser failed on a file (%s); using line-window chunks", type(exc).__name__)
            stats.files_failed += 1
            pf = ParsedFile(rel, detect_language(rel), _line_count(rtext), error=type(exc).__name__)
        with timer.stage("chunk"):
            chunks = chunk_parsed_file(repo_id, pf, rtext)
        new_chunks.extend(chunks)
        if len(new_chunks) > MAX_REPO_CHUNKS:
            raise IndexingError(f"Repository produces more than {MAX_REPO_CHUNKS} chunks; refusing to index it.")
        parsed_dicts[rel] = pf.to_dict()
        with timer.stage("stage_sources"):
            store.stage_source(repo_id, rel, rtext)
        todo.append(rel)
        files[rel] = {"sha": sha, "raw_sha": raw_sha, "lines": _line_count(rtext), "language": pf.language,
                      "redactions": red.total}
        if len(todo) % 25 == 0:
            progress("parsing", len(files), 0, f"Parsed {len(todo)} changed files ({len(files)} scanned)",
                     elapsed_s=round(timer.elapsed, 1))
    timer.add("discover", time.perf_counter() - t_scan - sum(timer.stages.get(k, 0) for k in ("read", "redact", "parse", "chunk", "stage_sources")))
    if not files:
        store.discard_staged_sources(repo_id)
        raise IndexingError("Repository contains no indexable source files (empty, or only binary/ignored files).")

    removed = sorted(p for p in old_files if p not in files)
    stats.files_added = sum(1 for p in todo if p not in old_files)
    stats.files_changed = len(todo) - stats.files_added
    stats.files_removed = len(removed)
    stats.files_unchanged = len(files) - len(todo)
    touched = set(todo) | set(removed)
    for d in parsed_dicts.values():
        stats.parsers[d["parser"]] = stats.parsers.get(d["parser"], 0) + 1

    # ---- 2. vectors: reuse where the embedded text is unchanged, embed the rest ---------------------------
    t_reuse = time.perf_counter()
    reusable: dict[str, str] = {}             # emb_sha -> existing point id
    if same_model:
        scope = old_catalog if not incremental else [c for c in old_catalog if c["file_path"] in touched]
        for c in scope:
            if c.get("emb_sha"):
                reusable.setdefault(c["emb_sha"], c["chunk_id"])
    wanted = {reusable[c.emb_sha] for c in new_chunks if c.emb_sha in reusable}
    old_vectors = vstore.get_vectors(coll, sorted(wanted)) if wanted else {}
    vectors: list[list[float] | None] = [None] * len(new_chunks)
    to_embed: list[int] = []
    for i, c in enumerate(new_chunks):
        v = old_vectors.get(reusable.get(c.emb_sha, ""))
        if v is not None:
            vectors[i] = v
            stats.chunks_vector_reused += 1
        else:
            to_embed.append(i)
    timer.add("embed_reuse", time.perf_counter() - t_reuse)

    progress("embedding", 0, len(to_embed), f"Embedding {len(to_embed)} chunks", elapsed_s=round(timer.elapsed, 1))
    t_emb = time.perf_counter()
    for b in range(0, len(to_embed), embed_batch):
        idx = to_embed[b:b + embed_batch]
        tb = time.perf_counter()
        for i, v in zip(idx, embedder.embed_passages([new_chunks[i].embedding_text() for i in idx]), strict=True):
            vectors[i] = v
        timer.batch_s.append(time.perf_counter() - tb)
        done = min(b + embed_batch, len(to_embed))
        rate = done / max(time.perf_counter() - t_emb, 1e-6)
        eta = round((len(to_embed) - done) / rate, 1) if done >= embed_batch and done < len(to_embed) else None
        progress("embedding", done, len(to_embed), f"Embedded {done}/{len(to_embed)} chunks",
                 elapsed_s=round(timer.elapsed, 1), eta_s=eta)
    timer.add("embed", time.perf_counter() - t_emb)
    embedded_now = [vectors[i] for i in to_embed]
    stats.chunks_without_vector = sum(1 for v in embedded_now if v is None)
    stats.chunks_embedded = len(to_embed) - stats.chunks_without_vector

    # ---- 3. write: upsert new points, then delete stale ones ----------------------------------------------
    progress("storing", 0, 1, "Writing vectors", elapsed_s=round(timer.elapsed, 1))
    dim = next((len(v) for v in vectors if v is not None), None)
    if dim is not None:
        vstore.ensure_collection(coll, dim)
    elif not vstore.exists(coll) and new_chunks:
        store.discard_staged_sources(repo_id)
        raise IndexingError("The embedding provider rejected every chunk; nothing could be indexed.")
    payloads = [c.payload() for c in new_chunks]
    old_ids_touched = {c["chunk_id"] for c in old_catalog if c["file_path"] in touched} if same_model else set()
    upserts = [(p, v) for p, v in zip(payloads, vectors, strict=True)
               if v is not None and not (incremental and p["chunk_id"] in old_ids_touched
                                         and v is old_vectors.get(p["chunk_id"]))]
    with timer.stage("vector_upsert"):
        vstore.upsert(coll, [p for p, _ in upserts], [v for _, v in upserts])
    timer.count("points_upserted", len(upserts))
    keep_ids = [p["chunk_id"] for p, v in zip(payloads, vectors, strict=True) if v is not None]
    with timer.stage("vector_delete"):
        if incremental:
            vstore.delete_stale(coll, repo_id, keep_ids, sorted(touched))
        elif vstore.exists(coll):
            vstore.delete_stale(coll, repo_id, keep_ids, None)

    # ---- 4. commit: sources, catalog, parse output, graph, manifest (commit point) ------------------------
    # Order: catalog -> parse output/graph -> live sources -> manifest. Until the manifest is written, the
    # previous manifest stays authoritative; any chunk whose text does not match the live source is dropped
    # by citation validation, and the next run re-diffs against the old manifest.
    t_cat = time.perf_counter()
    kept = [c for c in old_catalog if c["file_path"] not in touched] if incremental else []
    all_chunks = kept + payloads
    store.save_chunks(repo_id, all_chunks)
    timer.add("catalog", time.perf_counter() - t_cat)
    with timer.stage("graph"):
        graph = build_graph({p: parsed_from_dict(d) for p, d in parsed_dicts.items() if p in files},
                            read_package_json(str(root)))
        store.save_parsed(repo_id, {p: d for p, d in parsed_dicts.items() if p in files})
        store.save_graph(repo_id, graph)
    t_src = time.perf_counter()
    store.commit_staged_sources(repo_id)
    for p in removed:
        store.delete_source(repo_id, p)
    timer.add("catalog", time.perf_counter() - t_src)

    per_file: dict[str, int] = {}
    for c in all_chunks:
        per_file[c["file_path"]] = per_file.get(c["file_path"], 0) + 1
    stats.files_indexed = len(files)
    stats.chunks_total = len(all_chunks)
    timer.count("files_seen", stats.files_seen)
    timer.count("files_ignored", sum(stats.skipped.values()))
    timer.count("files_indexed", len(files))
    timer.count("files_parsed", len(todo))
    timer.count("files_failed", stats.files_failed)
    timer.count("chunks_created", len(new_chunks))
    timer.count("chunks_embedded", stats.chunks_embedded)
    timer.count("chunks_vector_reused", stats.chunks_vector_reused)
    timer.count("chunks_reused", len(kept))
    timer.count("embed_requests", len(timer.batch_s))
    with timer.stage("manifest"):
        stats.duration_s = round(time.time() - t0, 2)
        manifest = {
            "repo_id": repo_id,
            "pipeline_version": PIPELINE_VERSION,
            "embedding_version": embedder.version,
            "embedding_model": embedder.model_id,
            "collection": coll,
            "indexed_at": time.time(),
            "files": {p: {**e, "chunks": per_file.get(p, 0)} for p, e in files.items()},
            "stats": asdict(stats),
        }
        store.save_manifest(repo_id, manifest)
    with timer.stage("finalize"):
        if not same_model:
            dropped = vstore.drop_repo_collections(repo_id, keep=coll)
            if dropped:
                logger.info("Dropped %d superseded collection(s)", len(dropped))
    stats.perf = timer.report()
    progress("done", 1, 1, "Index ready", elapsed_s=round(timer.elapsed, 1))
    logger.info("Indexed %s (%s): %d files (%d added, %d changed, %d removed, %d unchanged), %d chunks "
                "(%d embedded, %d vectors reused) in %.1fs", repo_id, stats.mode, stats.files_indexed,
                stats.files_added, stats.files_changed, stats.files_removed, stats.files_unchanged, stats.chunks_total,
                stats.chunks_embedded, stats.chunks_vector_reused, stats.duration_s)
    return stats
