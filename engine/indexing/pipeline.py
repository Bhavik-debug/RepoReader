"""Index a repository checkout: filter -> redact -> parse -> chunk -> embed -> store.

Incremental by default: files are compared by SHA-256 of their (redacted) content against the previous
manifest; only added/changed files are re-parsed and re-embedded, and the vectors of changed/removed files
are deleted by file path before the new ones are written. A change of embedding model (version) triggers a
full rebuild into a NEW collection; the old collection keeps serving until the new one is complete.

Recovery: the manifest is written last. If a run dies midway, the next run diffs against the old manifest,
so every partially processed file is detected as changed and replaced (point ids are deterministic, and
deletes are by file path, so no duplicates or stale vectors survive a retry).
"""
from __future__ import annotations

import hashlib
import logging
import os
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from collections.abc import Callable

from indexing.chunker import chunk_parsed_file
from indexing.file_filter import exclusion_reason, looks_minified
from indexing.graph import build_graph, read_package_json
from indexing.parsers import parse_file, parsed_from_dict
from indexing.redact import redact
from indexing.store import RepoStore
from vector_db import QdrantManager, collection_name

logger = logging.getLogger("RepoReader.indexing")

ProgressFn = Callable[[str, int, int, str], None]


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
    chunks_total: int = 0
    chunks_embedded: int = 0
    chunks_without_vector: int = 0  # rejected by the embedding provider; still lexically searchable
    redactions: int = 0
    skipped: dict = field(default_factory=dict)
    parsers: dict = field(default_factory=dict)
    duration_s: float = 0.0


def _noop(*_a) -> None:
    return None


def collect_files(root: Path, max_files: int, stats: IndexStats) -> dict[str, str]:
    """rel_path -> redacted text for every indexable file under root."""
    out: dict[str, str] = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        rel_dir = os.path.relpath(dirpath, root).replace("\\", "/")
        rel_dir = "" if rel_dir == "." else rel_dir
        # prune excluded directories early (don't descend into node_modules etc.)
        dirnames[:] = [d for d in dirnames if exclusion_reason(f"{rel_dir}/{d}/x".lstrip("/")) != "excluded_dir"
                       and not os.path.islink(os.path.join(dirpath, d))]
        for name in sorted(filenames):
            rel = f"{rel_dir}/{name}".lstrip("/")
            stats.files_seen += 1
            reason = exclusion_reason(rel, os.path.join(dirpath, name))
            if reason is None:
                try:
                    with open(os.path.join(dirpath, name), encoding="utf-8", errors="replace") as f:
                        text = f.read()
                except OSError:
                    reason = "unreadable"
                else:
                    if looks_minified(text):
                        reason = "generated"
            if reason:
                stats.skipped[reason] = stats.skipped.get(reason, 0) + 1
                continue
            if len(out) >= max_files:
                raise IndexingError(f"Repository has more than {max_files} indexable files; refusing to index it.")
            red = redact(text)
            stats.redactions += red.total
            out[rel] = red.text
    return out


def index_repository(repo_id: str, root: Path, *, embedder, vstore: QdrantManager, store: RepoStore,
                     mode: str = "incremental", progress: ProgressFn = _noop, max_files: int = 20000,
                     embed_batch: int = 64) -> IndexStats:
    t0 = time.time()
    stats = IndexStats(embedding_version=embedder.version)
    progress("scanning", 0, 0, "Scanning repository files")
    files = collect_files(root, max_files, stats)
    if not files:
        raise IndexingError("Repository contains no indexable source files (empty, or only binary/ignored files).")

    new_coll = collection_name(repo_id, embedder.version)
    old = store.load_manifest(repo_id) if mode == "incremental" else None
    incremental = bool(old and old.get("embedding_version") == embedder.version and vstore.exists(new_coll))
    stats.mode = "incremental" if incremental else "full"
    old_files = (old or {}).get("files", {}) if incremental else {}

    shas = {p: hashlib.sha256(t.encode("utf-8")).hexdigest() for p, t in files.items()}
    added = [p for p in files if p not in old_files]
    changed = [p for p in files if p in old_files and old_files[p]["sha"] != shas[p]]
    removed = [p for p in old_files if p not in files]
    unchanged = [p for p in files if p in old_files and old_files[p]["sha"] == shas[p]]
    stats.files_added, stats.files_changed = len(added), len(changed)
    stats.files_removed, stats.files_unchanged = len(removed), len(unchanged)
    todo = sorted(added + changed)

    # parse + chunk the files that need work
    old_parsed = store.load_parsed(repo_id) if incremental else {}
    parsed_dicts: dict[str, dict] = {p: old_parsed[p] for p in unchanged if p in old_parsed}
    new_chunks = []
    for i, path in enumerate(todo, 1):
        pf = parse_file(path, files[path])
        parsed_dicts[path] = pf.to_dict()
        new_chunks.extend(chunk_parsed_file(repo_id, pf, files[path]))
        if i % 25 == 0 or i == len(todo):
            progress("parsing", i, len(todo), f"Parsed {i}/{len(todo)} files")
    for p in unchanged:  # parse output missing from an older index version -> re-parse cheaply (no embedding)
        if p not in parsed_dicts:
            parsed_dicts[p] = parse_file(p, files[p]).to_dict()
    for d in parsed_dicts.values():
        stats.parsers[d["parser"]] = stats.parsers.get(d["parser"], 0) + 1

    # embed (only new/changed chunks)
    vectors: list[list[float] | None] = []
    for i in range(0, len(new_chunks), embed_batch):
        batch = new_chunks[i:i + embed_batch]
        vectors.extend(embedder.embed_passages([c.embedding_text() for c in batch]))
        progress("embedding", min(i + embed_batch, len(new_chunks)), len(new_chunks),
                 f"Embedded {min(i + embed_batch, len(new_chunks))}/{len(new_chunks)} chunks")
    stats.chunks_without_vector = sum(1 for v in vectors if v is None)
    stats.chunks_embedded = len(new_chunks) - stats.chunks_without_vector

    # write vectors: delete everything for touched files, then upsert their fresh chunks
    progress("storing", 0, 1, "Writing vectors")
    dim = next((len(v) for v in vectors if v is not None), None)
    if dim is not None:
        vstore.ensure_collection(new_coll, dim)
    elif not vstore.exists(new_coll):
        raise IndexingError("No chunks were produced from the repository files.")
    vstore.delete_files(new_coll, repo_id, sorted(changed + removed))
    payloads = [c.payload() for c in new_chunks]
    with_vec = [(p, v) for p, v in zip(payloads, vectors, strict=True) if v is not None]
    vstore.upsert(new_coll, [p for p, _ in with_vec], [v for _, v in with_vec])

    # chunk catalog + redacted sources
    touched = set(changed) | set(removed)
    kept = [c for c in (store.load_chunks(repo_id) if incremental else []) if c["file_path"] not in touched]
    all_chunks = kept + payloads
    store.save_chunks(repo_id, all_chunks)
    for p in todo:
        store.write_source(repo_id, p, files[p])
    for p in removed:
        store.delete_source(repo_id, p)

    by_file: dict[str, list[str]] = {}
    for c in all_chunks:
        by_file.setdefault(c["file_path"], []).append(c["chunk_id"])
    graph = build_graph({p: parsed_from_dict(d) for p, d in parsed_dicts.items() if p in files},
                        read_package_json(str(root)))
    store.save_parsed(repo_id, {p: d for p, d in parsed_dicts.items() if p in files})
    store.save_graph(repo_id, graph)

    stats.files_indexed = len(files)
    stats.chunks_total = len(all_chunks)
    stats.duration_s = round(time.time() - t0, 2)
    manifest = {
        "repo_id": repo_id,
        "embedding_version": embedder.version,
        "embedding_model": embedder.model_id,
        "collection": new_coll,
        "indexed_at": time.time(),
        "files": {p: {"sha": shas[p], "lines": files[p].count("\n") + (0 if files[p].endswith("\n") else 1),
                      "language": parsed_dicts[p]["language"], "chunks": len(by_file.get(p, []))} for p in files},
        "stats": asdict(stats),
    }
    store.save_manifest(repo_id, manifest)
    if not incremental:
        dropped = vstore.drop_repo_collections(repo_id, keep=new_coll)
        if dropped:
            logger.info("Dropped superseded collections: %s", dropped)
    progress("done", 1, 1, "Index ready")
    logger.info("Indexed %s (%s): %d files (%d added, %d changed, %d removed, %d unchanged), %d chunks in %.1fs",
                repo_id, stats.mode, stats.files_indexed, stats.files_added, stats.files_changed, stats.files_removed,
                stats.files_unchanged, stats.chunks_total, stats.duration_s)
    return stats
