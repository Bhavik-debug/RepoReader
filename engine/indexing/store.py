"""Engine-local storage for each indexed repository:

    <ENGINE_DATA_DIR>/repos/<repo_id>/
        manifest.json   files -> sha/lines/language/chunk ids, embedding version, collection, stats
        graph.json      structure graph (architecture + impact analysis)
        chunks.jsonl    chunk payloads (lexical index + citation validation)
        sources/<path>  REDACTED copy of every indexed file (source viewer + line-range validation)

Security: repo ids are validated, and file access only goes through paths listed in the manifest and resolved
inside sources/ (no client-supplied path ever reaches the filesystem directly).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
from pathlib import Path

REPO_ID_RE = re.compile(r"^[A-Za-z0-9_\-]{1,160}$")


class InvalidRepoId(ValueError):
    pass


def check_repo_id(repo_id: str) -> str:
    if not REPO_ID_RE.match(repo_id or ""):
        raise InvalidRepoId("Invalid repository id.")
    return repo_id


def _atomic_write(path: Path, data: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp_")
    with os.fdopen(fd, "w", encoding="utf-8", newline="") as f:
        f.write(data)
    os.replace(tmp, path)


class RepoStore:
    def __init__(self, data_dir: Path):
        self.root = Path(data_dir) / "repos"
        self.root.mkdir(parents=True, exist_ok=True)

    def repo_dir(self, repo_id: str) -> Path:
        return self.root / check_repo_id(repo_id)

    # ---- manifest / graph / chunks -------------------------------------------------------------
    def load_manifest(self, repo_id: str) -> dict | None:
        p = self.repo_dir(repo_id) / "manifest.json"
        if not p.exists():
            return None
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    def save_manifest(self, repo_id: str, manifest: dict) -> None:
        _atomic_write(self.repo_dir(repo_id) / "manifest.json", json.dumps(manifest))

    def load_graph(self, repo_id: str) -> dict | None:
        p = self.repo_dir(repo_id) / "graph.json"
        if not p.exists():
            return None
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    def save_graph(self, repo_id: str, graph: dict) -> None:
        _atomic_write(self.repo_dir(repo_id) / "graph.json", json.dumps(graph))

    def load_chunks(self, repo_id: str) -> list[dict]:
        p = self.repo_dir(repo_id) / "chunks.jsonl"
        if not p.exists():
            return []
        with open(p, encoding="utf-8") as f:
            return [json.loads(line) for line in f if line.strip()]

    def save_chunks(self, repo_id: str, chunks: list[dict]) -> None:
        _atomic_write(self.repo_dir(repo_id) / "chunks.jsonl", "\n".join(json.dumps(c) for c in chunks) + "\n")

    def load_parsed(self, repo_id: str) -> dict:
        p = self.repo_dir(repo_id) / "parsed.json"
        if not p.exists():
            return {}
        with open(p, encoding="utf-8") as f:
            return json.load(f)

    def save_parsed(self, repo_id: str, parsed: dict) -> None:
        _atomic_write(self.repo_dir(repo_id) / "parsed.json", json.dumps(parsed))

    def chunks_mtime(self, repo_id: str) -> float:
        p = self.repo_dir(repo_id) / "chunks.jsonl"
        return p.stat().st_mtime if p.exists() else 0.0

    # ---- sources --------------------------------------------------------------------------------
    def _source_path(self, repo_id: str, rel_path: str) -> Path:
        base = (self.repo_dir(repo_id) / "sources").resolve()
        target = (base / rel_path).resolve()
        if base not in target.parents:
            raise PermissionError("Path escapes repository storage.")
        return target

    def write_source(self, repo_id: str, rel_path: str, text: str) -> None:
        _atomic_write(self._source_path(repo_id, rel_path), text)

    def stage_source(self, repo_id: str, rel_path: str, text: str) -> None:
        """Write a new/changed file to staging; it only replaces the live copy in commit_staged_sources()."""
        base = (self.repo_dir(repo_id) / "staging").resolve()
        target = (base / rel_path).resolve()
        if base not in target.parents:
            raise PermissionError("Path escapes repository storage.")
        _atomic_write(target, text)

    def commit_staged_sources(self, repo_id: str) -> int:
        staging = self.repo_dir(repo_id) / "staging"
        if not staging.exists():
            return 0
        n = 0
        for src in staging.rglob("*"):
            if src.is_file():
                rel = src.relative_to(staging).as_posix()
                dst = self._source_path(repo_id, rel)
                dst.parent.mkdir(parents=True, exist_ok=True)
                os.replace(src, dst)
                n += 1
        shutil.rmtree(staging, ignore_errors=True)
        return n

    def discard_staged_sources(self, repo_id: str) -> None:
        shutil.rmtree(self.repo_dir(repo_id) / "staging", ignore_errors=True)

    def delete_source(self, repo_id: str, rel_path: str) -> None:
        p = self._source_path(repo_id, rel_path)
        if p.exists():
            p.unlink()

    def read_source(self, repo_id: str, rel_path: str, manifest: dict | None = None) -> str:
        """Read an INDEXED file. Raises FileNotFoundError for anything not in the manifest."""
        manifest = manifest or self.load_manifest(repo_id) or {}
        if rel_path not in manifest.get("files", {}):
            raise FileNotFoundError(rel_path)
        with open(self._source_path(repo_id, rel_path), encoding="utf-8", newline="") as f:
            return f.read()

    def delete_repo(self, repo_id: str) -> bool:
        d = self.repo_dir(repo_id)
        if d.exists():
            shutil.rmtree(d)
            return True
        return False
