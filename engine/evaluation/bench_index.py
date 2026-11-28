"""Reproducible indexing benchmark.

For each fixture repository (eval/fixtures.json, pinned versions) it measures, with the production
`index_repository` code path:
  1. cold   : full index into an empty store/collection
  2. resync : incremental sync with no changes
  3. edit   : incremental sync after editing 3 files, deleting 1 and adding 1 (deterministic choice)
and optionally (--download) the real GitHub download + extraction time.

    cd engine
    venv/Scripts/python -m evaluation.bench_index --name baseline
    venv/Scripts/python -m evaluation.bench_index --name sweep --repos flask --batch-sizes 16,32,64,128

Uses the Docker Qdrant from docker-compose.yml when reachable (realistic upsert cost; collections are prefixed
`bench_` and dropped afterwards), otherwise in-memory Qdrant. Outputs eval/results/bench_<name>.json and
eval/reports/bench_<name>.md. Reports contain timings and counts only.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

ENGINE_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ENGINE_DIR))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(ENGINE_DIR.parent / ".env")

from config import Settings  # noqa: E402
from evaluation.fixtures import EVAL_DIR, load_fixture_specs, materialize  # noqa: E402
from indexing.perf import IndexTimer  # noqa: E402
from indexing.pipeline import index_repository  # noqa: E402
from indexing.store import RepoStore  # noqa: E402
from vector_db import QdrantManager  # noqa: E402

DEFAULT_REPOS = ["cors", "itsdangerous", "reporeader", "flask"]


def make_embedder(kind: str, batch_size: int | None, max_tokens: int = 512):
    s = Settings.from_env()
    if kind == "nvidia":
        from providers.embeddings import NvidiaEmbeddingProvider
        return NvidiaEmbeddingProvider("nvidia/nemotron-3.5-embed-1b", s.embedding_base_url, s.embedding_api_key, s,
                                       batch_size=batch_size or s.embedding_batch_size)
    from providers.embeddings import LocalHFEmbeddingProvider
    e = LocalHFEmbeddingProvider("sentence-transformers/all-MiniLM-L6-v2", max_tokens=max_tokens)
    if batch_size:
        e.batch_size = batch_size
    e.embed_query("warm up")  # model load is not indexing time
    return e


def mutate(root: Path) -> dict:
    """Deterministic small change set: edit 3 code files, delete 1, add 1."""
    code = sorted(p for p in root.rglob("*") if p.is_file() and p.suffix in (".py", ".js", ".jsx", ".ts")
                  and "test" not in p.as_posix().lower())
    if len(code) < 5:
        code = sorted(p for p in root.rglob("*") if p.is_file() and p.suffix in (".py", ".js", ".jsx", ".ts"))
    edited = code[:3]
    for p in edited:
        text = p.read_text(encoding="utf-8")
        mid = len(text.splitlines()) // 2
        lines = text.splitlines(keepends=True)
        comment = "# benchmark edit\n" if p.suffix == ".py" else "// benchmark edit\n"
        lines.insert(mid, comment)
        p.write_text("".join(lines), encoding="utf-8")
    deleted = code[3] if len(code) > 3 else None
    if deleted:
        deleted.unlink()
    added = root / ("bench_added.py")
    added.write_text("def bench_added(x):\n    \"\"\"Added by the indexing benchmark.\"\"\"\n    return x * 2\n", encoding="utf-8")
    return {"edited": 3, "deleted": 1 if deleted else 0, "added": 1}


def run_once(repo_id: str, root: Path, embedder, vstore, store, mode: str, batch: int) -> dict:
    timer = IndexTimer()
    t = time.perf_counter()
    stats = index_repository(repo_id, root, embedder=embedder, vstore=vstore, store=store, mode=mode,
                             timer=timer, embed_batch=batch)
    wall = time.perf_counter() - t
    files, chunks = stats.files_indexed, stats.chunks_total
    return {"mode": stats.mode, "wall_s": round(wall, 3), "files": files, "chunks": chunks,
            "added": stats.files_added, "changed": stats.files_changed, "removed": stats.files_removed,
            "unchanged": stats.files_unchanged, "chunks_embedded": stats.chunks_embedded,
            "ms_per_file": round(1000 * wall / max(files, 1), 2), "ms_per_chunk": round(1000 * wall / max(chunks, 1), 2),
            "perf": stats.perf}


def bench_repo(name: str, embedder, vstore, batch: int, download: bool) -> dict:
    out: dict = {"repo": name}
    src = materialize(name)
    if download:
        from downloader import download_github_zip, parse_github_target, safe_extract
        spec = load_fixture_specs()[name]
        if spec["kind"] == "url":
            owner, repo = spec["url"].split("github.com/")[1].split("/")[:2]
            ref = spec["url"].rsplit("/", 1)[-1].removesuffix(".zip")
            parse_github_target(f"https://github.com/{owner}/{repo}")
            with tempfile.TemporaryDirectory() as td:
                t = time.perf_counter()
                download_github_zip(owner, repo, os.path.join(td, "a.zip"), None, ref)
                out["download_s"] = round(time.perf_counter() - t, 3)
                t = time.perf_counter()
                safe_extract(os.path.join(td, "a.zip"), os.path.join(td, "x"))
                out["extract_s"] = round(time.perf_counter() - t, 3)
    with tempfile.TemporaryDirectory(prefix="rr_bench_") as td:
        work = Path(td) / "repo"
        shutil.copytree(src, work)
        store = RepoStore(Path(td) / "data")
        repo_id = f"bench_{name}"
        vstore.drop_repo_collections(repo_id)
        out["cold"] = run_once(repo_id, work, embedder, vstore, store, "full", batch)
        out["resync"] = run_once(repo_id, work, embedder, vstore, store, "incremental", batch)
        out["changes"] = mutate(work)
        out["edit"] = run_once(repo_id, work, embedder, vstore, store, "incremental", batch)
        out["full_reindex"] = run_once(repo_id, work, embedder, vstore, store, "full", batch)
        # integrity: vectors in Qdrant == chunk catalog (no duplicates, no stale points)
        manifest = store.load_manifest(repo_id)
        catalog = store.load_chunks(repo_id)
        out["integrity"] = {"qdrant_points": vstore.count(manifest["collection"]), "catalog_chunks": len(catalog),
                            "chunks_without_vector": sum(1 for _ in catalog) - vstore.count(manifest["collection"]),
                            "stale_paths": sorted({c["file_path"] for c in catalog} - set(manifest["files"]))}
        vstore.drop_repo_collections(repo_id)
    return out


def render(results: dict) -> str:
    L = [f"# Indexing benchmark `{results['name']}` ({results['generated_at']})", "",
         f"Embedder: `{results['embedder']}` · batch size: {results['batch_size']} · Qdrant: `{results['qdrant']}` · "
         f"git: `{results.get('git', '?')}`", "",
         "| repo | files | chunks | cold s | ms/file | ms/chunk | resync s | resync embedded | edit s | edit embedded | full re-index s | full re-index embedded |",
         "|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in results["repos"]:
        c, rs, e, fr = r["cold"], r["resync"], r["edit"], r.get("full_reindex")
        frs = f"{fr['wall_s']} | {fr['chunks_embedded']}" if fr else "– | –"
        L.append(f"| {r['repo']} | {c['files']} | {c['chunks']} | {c['wall_s']} | {c['ms_per_file']} | {c['ms_per_chunk']} | "
                 f"{rs['wall_s']} | {rs['chunks_embedded']} | {e['wall_s']} | {e['chunks_embedded']} | {frs} |")
    L.append("")
    L.append(f"Peak process RSS after all runs: {results['repos'][-1]['edit']['perf'].get('peak_rss_mb')} MB "
             "(process-wide peak, includes the embedding model).")
    L += ["", "## Stage breakdown (seconds)", ""]
    stages = sorted({k for r in results["repos"] for run in ("cold", "resync", "edit") for k in r[run]["perf"]["stages_s"]})
    L.append("| repo / run | " + " | ".join(stages) + " |")
    L.append("|---|" + "---|" * len(stages))
    for r in results["repos"]:
        for run in ("cold", "resync", "edit"):
            st = r[run]["perf"]["stages_s"]
            L.append(f"| {r['repo']} {run} | " + " | ".join(str(st.get(k, "")) for k in stages) + " |")
    L += ["", "## Counters", ""]
    for r in results["repos"]:
        for run in ("cold", "edit"):
            p = r[run]["perf"]
            L.append(f"- **{r['repo']} {run}**: {json.dumps(p['counts'])}; embed batches {json.dumps(p['embed_batches'])}")
    L += ["", "## Integrity after the edit sync", ""]
    for r in results["repos"]:
        L.append(f"- {r['repo']}: {json.dumps(r['integrity'])}" + (f"; download {r['download_s']} s, extract {r['extract_s']} s"
                                                                     if "download_s" in r else ""))
    return "\n".join(L) + "\n"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--name", required=True)
    ap.add_argument("--repos", default=",".join(DEFAULT_REPOS))
    ap.add_argument("--embedder", default="local", choices=["local", "nvidia"])
    ap.add_argument("--batch-sizes", default="64")
    ap.add_argument("--download", action="store_true")
    ap.add_argument("--memory-qdrant", action="store_true")
    ap.add_argument("--max-tokens", type=int, default=512, help="local embedder truncation (changes vectors)")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.WARNING)
    logging.getLogger("RepoReader.indexing").setLevel(logging.INFO)

    vstore = QdrantManager(":memory:")
    qdrant = ":memory:"
    if not args.memory_qdrant:
        host = os.getenv("QDRANT_HOST", "")
        if host and host != ":memory:":
            candidate = QdrantManager(host, os.getenv("QDRANT_API_KEY") or None)
            if candidate.health()[0]:
                vstore, qdrant = candidate, host
    import subprocess
    git = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True, check=False).stdout.strip()
    all_results = []
    for bs in [int(x) for x in args.batch_sizes.split(",")]:
        embedder = make_embedder(args.embedder, bs, args.max_tokens)
        res = {"name": args.name if len(args.batch_sizes.split(",")) == 1 else f"{args.name}_b{bs}",
               "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "git": git,
               "embedder": embedder.model_id, "batch_size": bs, "qdrant": qdrant, "repos": []}
        for r in args.repos.split(","):
            res["repos"].append(bench_repo(r, embedder, vstore, bs, args.download))
            c = res["repos"][-1]
            print(f"[b={bs}] {r}: cold {c['cold']['wall_s']}s resync {c['resync']['wall_s']}s edit {c['edit']['wall_s']}s "
                  f"(edit embedded {c['edit']['chunks_embedded']})", flush=True)
        all_results.append(res)
        (EVAL_DIR / "results").mkdir(exist_ok=True)
        (EVAL_DIR / "results" / f"bench_{res['name']}.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
        (EVAL_DIR / "reports" / f"bench_{res['name']}.md").write_text(render(res), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
