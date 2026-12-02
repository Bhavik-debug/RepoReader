"""Materialise the pinned evaluation repositories (eval/fixtures.json) into eval/.cache/.

git_archive fixtures are exported from this repository's own history with `git archive`, so they need no
network. url fixtures are downloaded once and cached; a sha256 in fixtures.json is verified when present.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import urllib.request
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
EVAL_DIR = REPO_ROOT / "eval"
CACHE_DIR = EVAL_DIR / ".cache"


def load_fixture_specs() -> dict:
    with open(EVAL_DIR / "fixtures.json", encoding="utf-8") as f:
        return json.load(f)["fixtures"]


def _safe_extract(zip_path: Path, dest: Path) -> None:
    with zipfile.ZipFile(zip_path) as zf:
        for member in zf.infolist():
            target = (dest / member.filename).resolve()
            if not str(target).startswith(str(dest.resolve())):
                raise ValueError(f"Unsafe path in fixture archive: {member.filename}")
        zf.extractall(dest)


def _single_root(path: Path) -> Path:
    entries = [p for p in path.iterdir()]
    if len(entries) == 1 and entries[0].is_dir():
        return entries[0]
    return path


def materialize(name: str) -> Path:
    """Return the root directory of fixture `name`, creating it in the cache if needed."""
    spec = load_fixture_specs()[name]
    out = CACHE_DIR / name
    marker = out / ".materialized"
    if marker.exists():
        return _single_root(out / "src")

    if out.exists():
        shutil.rmtree(out)
    (out / "src").mkdir(parents=True)
    zip_path = out / "archive.zip"

    if spec["kind"] == "git_archive":
        subprocess.run(
            ["git", "archive", "--format=zip", "-o", str(zip_path), spec["commit"]],
            cwd=REPO_ROOT, check=True, capture_output=True,
        )
    elif spec["kind"] == "url":
        with urllib.request.urlopen(spec["url"], timeout=120) as resp, open(zip_path, "wb") as f:  # noqa: S310 (pinned https URL)
            shutil.copyfileobj(resp, f)
        if spec.get("sha256"):
            digest = hashlib.sha256(zip_path.read_bytes()).hexdigest()
            if digest != spec["sha256"]:
                raise ValueError(f"Fixture {name} checksum mismatch: {digest}")
    else:
        raise ValueError(f"Unknown fixture kind {spec['kind']}")

    _safe_extract(zip_path, out / "src")
    os.remove(zip_path)
    marker.write_text("ok", encoding="utf-8")
    return _single_root(out / "src")
