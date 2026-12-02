"""RepoReader AI engine (FastAPI).

Internal service: it is called only by the Express backend (which owns users, auth and repository
ownership) and binds to 127.0.0.1 by default. Every endpoint except /health requires the shared
`X-Engine-Key` (ENGINE_API_KEY). Provider API keys never leave this process.
"""
from __future__ import annotations

import hmac
import json
import logging
import os
import shutil
import tempfile
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal, Optional

from dotenv import load_dotenv

load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), "..", ".env"))

import requests  # noqa: E402
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request  # noqa: E402
from fastapi.concurrency import run_in_threadpool  # noqa: E402
from fastapi.responses import StreamingResponse  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from answer.citations import apply_validation, citation_record, validate_answer, validate_chunk  # noqa: E402
from answer.prompt import ABSTAIN_MARKER, build_messages  # noqa: E402
from config import Settings  # noqa: E402
from downloader import DownloadError, download_github_zip, parse_github_target, safe_extract  # noqa: E402
from indexing.graph import impact_analysis  # noqa: E402
from indexing.perf import IndexTimer  # noqa: E402
from indexing.pipeline import PIPELINE_VERSION, IndexingError, index_repository  # noqa: E402
from indexing.store import InvalidRepoId, RepoStore, check_repo_id  # noqa: E402
from providers.base import ProviderError  # noqa: E402
from providers.embeddings import build_embedding_provider  # noqa: E402
from providers.llm import ChatMessage, build_chat_provider  # noqa: E402
from providers.rerank import build_reranker  # noqa: E402
from retrieval.retriever import HybridRetriever  # noqa: E402
from vector_db import QdrantManager  # noqa: E402

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(name)s: %(message)s")
for _noisy in ("httpx", "httpcore"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)
logger = logging.getLogger("RepoReader.Engine")


# ------------------------------------------------------------------------------------- wiring -------
class Engine:
    """Holds the configured components. Construction failures (e.g. hosted model blocked by policy) are
    recorded and reported by /health instead of crashing the service."""

    def __init__(self, settings: Settings, vstore: QdrantManager | None = None):
        self.settings = settings
        self.store = RepoStore(settings.data_dir)
        self.vstore = vstore or QdrantManager(settings.qdrant_host, settings.qdrant_api_key)
        self.errors: dict[str, str] = {}
        self.embedder = self._build("embedding", lambda: build_embedding_provider(settings))
        self.reranker = self._build("rerank", lambda: build_reranker(settings))
        self.chat = self._build("llm", lambda: build_chat_provider(settings))
        self.retriever = HybridRetriever(settings, self.store, self.vstore, self.embedder, self.reranker,
                                         use_vector=self.embedder is not None)
        self.jobs: dict[str, Future] = {}
        self.jobs_lock = threading.Lock()
        self.executor = ThreadPoolExecutor(max_workers=int(os.getenv("INDEX_WORKERS", "1")), thread_name_prefix="index")
        self._probe_cache: tuple[float, dict] | None = None

    def _build(self, what: str, fn):
        try:
            return fn()
        except ProviderError as err:
            self.errors[what] = err.message
            logger.error("%s provider not available: %s", what, err.message)
            return None


ENGINE: Engine | None = None


def get_engine() -> Engine:
    global ENGINE
    if ENGINE is None:
        ENGINE = Engine(Settings.from_env())
    return ENGINE


@asynccontextmanager
async def lifespan(_app: FastAPI):
    eng = get_engine()
    if not eng.settings.engine_api_key:
        logger.warning("ENGINE_API_KEY is not set: only loopback clients are accepted (development mode).")

    def warm():
        try:
            if eng.embedder is not None and not eng.embedder.hosted:
                eng.embedder.embed_query("warm up")
            if eng.reranker is not None and not getattr(eng.reranker, "hosted", False):
                eng.reranker.score("warm up", ["warm up"])
            logger.info("Local models ready.")
        except Exception as exc:  # noqa: BLE001
            logger.error("Model warm-up failed: %s", exc)
    threading.Thread(target=warm, daemon=True).start()
    ok, msg = eng.vstore.health()
    (logger.info if ok else logger.error)("Qdrant: %s", msg)
    yield
    eng.executor.shutdown(wait=False, cancel_futures=True)


app = FastAPI(title="RepoReader AI Engine", lifespan=lifespan, docs_url=None, redoc_url=None)


def require_engine_key(request: Request, x_engine_key: Optional[str] = Header(default=None)) -> None:
    expected = get_engine().settings.engine_api_key
    if expected:
        if not x_engine_key or not hmac.compare_digest(x_engine_key, expected):
            raise HTTPException(status_code=401, detail="Unauthorized")
        return
    host = request.client.host if request.client else ""
    if host not in ("127.0.0.1", "::1", "localhost", "testclient"):
        raise HTTPException(status_code=401, detail="Unauthorized")


def repo_or_404(repo_id: str) -> dict:
    try:
        check_repo_id(repo_id)
    except InvalidRepoId:
        raise HTTPException(status_code=400, detail="Invalid repository id.") from None
    manifest = get_engine().store.load_manifest(repo_id)
    if not manifest:
        raise HTTPException(status_code=404, detail="This repository has no index. Re-index it and try again.")
    return manifest


# ------------------------------------------------------------------------------------- health -------
def _probe_providers(eng: Engine) -> dict:
    """Live reachability check (cached 60 s). Sends only a fixed probe string, never repository content."""
    now = time.time()
    if eng._probe_cache and now - eng._probe_cache[0] < 60:
        return eng._probe_cache[1]
    out: dict = {}

    def probe(name, fn):
        t = time.time()
        try:
            fn()
            out[name] = {"reachable": True, "latency_ms": round((time.time() - t) * 1000)}
        except ProviderError as err:
            out[name] = {"reachable": False, "error": err.kind}
        except Exception as exc:  # noqa: BLE001
            out[name] = {"reachable": False, "error": type(exc).__name__}
    if eng.chat is not None:
        probe("llm", lambda: eng.chat.primary.complete([ChatMessage("user", "Reply with: ok")], max_tokens=3, temperature=0))
    if eng.embedder is not None and eng.embedder.hosted:
        probe("embedding", lambda: eng.embedder.embed_query("health probe"))
    if eng.reranker is not None and getattr(eng.reranker, "hosted", False):
        probe("rerank", lambda: eng.reranker.primary.score("health probe", ["probe passage"]))
    eng._probe_cache = (now, out)
    return out


@app.get("/health")
async def health(probe: bool = False, x_engine_key: Optional[str] = Header(default=None)):
    eng = get_engine()
    qdrant_ok, qdrant_msg = eng.vstore.health()
    body = {
        "status": "ok" if qdrant_ok and eng.embedder is not None and eng.chat is not None else "degraded",
        "qdrant": qdrant_msg,
        "providers": eng.settings.public_view(),
        "provider_errors": eng.errors,
        "local_models_loaded": {
            "embedding": bool(eng.embedder and eng.embedder.is_loaded()),
            "rerank": bool(eng.reranker and eng.reranker.is_loaded()),
        },
        "privacy": ("hosted inference ENABLED: selected code snippets and questions are sent to the configured "
                    "hosted providers" if eng.settings.allow_hosted_inference
                    else "hosted inference DISABLED: no repository content leaves this machine"),
    }
    expected = eng.settings.engine_api_key
    if probe and (not expected or (x_engine_key and hmac.compare_digest(x_engine_key, expected))):
        body["reachability"] = await run_in_threadpool(_probe_providers, eng)
    return body


# ----------------------------------------------------------------------------------- indexing -------
class IndexRequest(BaseModel):
    repo_url: str = Field(max_length=300)
    repo_id: str = Field(max_length=160)
    github_token: Optional[str] = Field(default=None, max_length=300)
    mode: Literal["incremental", "full"] = "incremental"


class _Reporter:
    """Posts indexing status to Express (throttled), authenticated with the shared callback secret."""

    def __init__(self, repo_id: str, settings: Settings):
        backend = os.getenv("BACKEND_URL", f"http://localhost:{os.getenv('PORT', '5000')}")
        self.url = f"{backend}/api/repos/{repo_id}/callback"
        self.headers = {"X-Engine-Key": settings.callback_secret} if settings.callback_secret else {}
        self.last = 0.0
        self.phase = ""
        self._pending: dict | None = None
        self._cv = threading.Condition()
        self._stopped = False
        threading.Thread(target=self._sender, daemon=True, name="progress-sender").start()

    def _sender(self) -> None:
        """Posts progress off the indexing thread (latest-wins), so indexing never waits on the backend."""
        while True:
            with self._cv:
                while self._pending is None and not self._stopped:
                    self._cv.wait()
                if self._stopped and self._pending is None:
                    return
                payload, self._pending = self._pending, None
            self.post(payload)

    def close(self) -> None:
        with self._cv:
            self._pending = None
            self._stopped = True
            self._cv.notify()

    def post(self, payload: dict, final: bool = False) -> None:
        attempts = 3 if final else 1
        for attempt in range(1, attempts + 1):
            try:
                requests.post(self.url, json=payload, headers=self.headers, timeout=10).raise_for_status()
                return
            except Exception as err:  # noqa: BLE001
                logger.warning("Callback to backend failed (attempt %d/%d): %s", attempt, attempts, type(err).__name__)
                if attempt < attempts:
                    time.sleep(2 * attempt)

    def progress(self, phase: str, done: int, total: int, message: str, elapsed_s: float | None = None,
                 eta_s: float | None = None) -> None:
        now = time.time()
        # throttle, but never drop a stage transition (the UI shows the stage list)
        if phase == self.phase and phase != "done" and now - self.last < 1.5:
            return
        self.last, self.phase = now, phase
        with self._cv:
            self._pending = {"status": "INDEXING", "progress": {"phase": phase, "done": done, "total": total,
                                                                "message": message, "elapsedS": elapsed_s, "etaS": eta_s}}
            self._cv.notify()


def run_index_job(eng: Engine, req: IndexRequest) -> dict:
    reporter = _Reporter(req.repo_id, eng.settings)
    tmp = tempfile.mkdtemp(prefix="repo_reader_")
    try:
        if eng.embedder is None:
            raise IndexingError(f"Embedding provider unavailable: {eng.errors.get('embedding', 'not configured')}")
        owner, repo, ref = parse_github_target(req.repo_url)
        timer = IndexTimer()
        reporter.progress("downloading", 0, 1, f"Downloading {owner}/{repo}")
        zip_path = os.path.join(tmp, "archive.zip")
        with timer.stage("download"):
            download_github_zip(owner, repo, zip_path, req.github_token or os.getenv("GITHUB_TOKEN") or None, ref,
                                max_bytes=eng.settings.max_repo_zip_bytes)
        reporter.progress("extracting", 0, 1, "Extracting archive")
        with timer.stage("extract"):
            root = safe_extract(zip_path, os.path.join(tmp, "x"), max_total_bytes=eng.settings.max_extracted_bytes)
        os.remove(zip_path)
        stats = index_repository(req.repo_id, Path(root), embedder=eng.embedder, vstore=eng.vstore, store=eng.store,
                                 mode=req.mode, progress=reporter.progress, max_files=eng.settings.max_repo_files,
                                 timer=timer)
        logger.info("Index perf for %s: %s", req.repo_id, json.dumps(stats.perf))
        eng.retriever.invalidate(req.repo_id)
        payload = {"status": "READY", "chunkCount": stats.chunks_total, "fileCount": stats.files_indexed,
                   "stats": {"mode": stats.mode, "added": stats.files_added, "changed": stats.files_changed,
                             "removed": stats.files_removed, "unchanged": stats.files_unchanged,
                             "chunksEmbedded": stats.chunks_embedded, "chunksWithoutVector": stats.chunks_without_vector,
                             "chunksVectorReused": stats.chunks_vector_reused, "filesFailed": stats.files_failed,
                             "stagesS": stats.perf.get("stages_s"),
                             "redactions": stats.redactions,
                             "skipped": stats.skipped, "parsers": stats.parsers, "durationS": stats.duration_s,
                             "embeddingModel": eng.embedder.model_id}}
        reporter.close()
        reporter.post(payload, final=True)
        return payload
    except (DownloadError, IndexingError, ValueError, ProviderError) as e:
        msg = e.message if isinstance(e, ProviderError) else str(e)
        logger.error("Indexing failed for %s: %s", req.repo_id, msg)
        reporter.close()
        reporter.post({"status": "FAILED", "error": msg[:300]}, final=True)
        return {"status": "FAILED", "error": msg}
    except Exception as e:  # noqa: BLE001
        logger.exception("Unexpected indexing error for %s", req.repo_id)
        detail = str(e).splitlines()[0][:140] if str(e) else ""
        msg = (f"Indexing failed in the AI engine ({type(e).__name__}{': ' + detail if detail else ''}). "
               "Check the engine logs and retry.")
        reporter.close()
        reporter.post({"status": "FAILED", "error": msg}, final=True)
        return {"status": "FAILED", "error": msg}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


@app.post("/index-repo", dependencies=[Depends(require_engine_key)])
async def index_repo(payload: IndexRequest):
    eng = get_engine()
    try:
        check_repo_id(payload.repo_id)
        parse_github_target(payload.repo_url)
    except (ValueError, InvalidRepoId) as e:
        raise HTTPException(status_code=400, detail=str(e)) from None
    with eng.jobs_lock:
        running = eng.jobs.get(payload.repo_id)
        if running and not running.done():
            return {"status": "already_running"}
        eng.jobs[payload.repo_id] = eng.executor.submit(run_index_job, eng, payload)
    return {"status": "accepted", "message": "Indexing has started in the background."}


@app.get("/repos/{repo_id}/status", dependencies=[Depends(require_engine_key)])
async def repo_status(repo_id: str):
    manifest = repo_or_404(repo_id)
    job = get_engine().jobs.get(repo_id)
    eng = get_engine()
    current = getattr(eng.embedder, "version", None)
    return {"indexed_at": manifest["indexed_at"], "embedding_model": manifest["embedding_model"],
            "files": len(manifest["files"]), "stats": manifest["stats"],
            "embedding_current": manifest.get("embedding_version") == current,
            "pipeline_current": manifest.get("pipeline_version") == PIPELINE_VERSION,
            "job_running": bool(job and not job.done())}


@app.delete("/repos/{repo_id}", dependencies=[Depends(require_engine_key)])
async def delete_repo(repo_id: str):
    try:
        check_repo_id(repo_id)
    except InvalidRepoId:
        raise HTTPException(status_code=400, detail="Invalid repository id.") from None
    eng = get_engine()
    dropped = eng.vstore.drop_repo_collections(repo_id)
    removed = eng.store.delete_repo(repo_id)
    eng.retriever.invalidate(repo_id)
    return {"deleted": removed, "collections_dropped": len(dropped)}


# --------------------------------------------------------------------------------------- chat -------
class HistoryMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(max_length=20000)


class ChatRequest(BaseModel):
    repo_id: str = Field(max_length=160)
    question: str = Field(min_length=1, max_length=8000)
    chat_history: list[HistoryMessage] = Field(default_factory=list, max_length=50)


def _sse(obj: dict) -> str:
    return f"data: {json.dumps(obj)}\n\n"


@app.post("/chat/query", dependencies=[Depends(require_engine_key)])
async def chat_query(payload: ChatRequest):
    eng = get_engine()
    if len(payload.question) > eng.settings.max_question_chars:
        raise HTTPException(status_code=413, detail=f"Question is too long (max {eng.settings.max_question_chars} characters).")
    manifest = repo_or_404(payload.repo_id)
    if eng.chat is None:
        raise HTTPException(status_code=503, detail=f"LLM unavailable: {eng.errors.get('llm', 'not configured')}")
    history = [m.model_dump() for m in payload.chat_history][-6:]
    t0 = time.time()
    try:
        result = await run_in_threadpool(eng.retriever.retrieve, payload.repo_id, payload.question, history)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="This repository has no index. Re-index it and try again.") from None

    read = lambda p: eng.store.read_source(payload.repo_id, p, manifest)  # noqa: E731
    verified, dropped = [], []
    for c in result.context:
        check = validate_chunk(c, manifest, read)
        (verified if check.ok else dropped).append(c if check.ok else {"file_path": c["file_path"], "reason": check.reason})
    if dropped:
        logger.warning("Dropped %d context chunks that failed validation (stale index?): %s", len(dropped), dropped)
    citations = [citation_record(i, c) for i, c in enumerate(verified, 1)]
    logger.info("chat repo=%s q_len=%d context=%s retrieval_ms=%d", payload.repo_id, len(payload.question),
                [f"{c['file_path']}:{c['start_line']}-{c['end_line']}" for c in verified], (time.time() - t0) * 1000)

    async def stream():
        yield _sse({"type": "retrieval", "debug": {**result.debug, "dropped_unverified": len(dropped),
                                                  "top_rerank_score": result.top_score}})
        yield _sse({"type": "citations", "citations": citations})
        if not verified:
            text = (f"{ABSTAIN_MARKER}: no indexed code matched this question, so I can't answer it from this "
                    "repository. Try naming a file, function or feature that exists in the codebase.")
            yield _sse({"type": "token", "token": text})
            v = validate_answer(text, citations, set(manifest["files"]))
            yield _sse({"type": "validation", **v.to_dict(), "citations": citations})
            yield _sse({"type": "done"})
            return
        messages = [ChatMessage(m["role"], m["content"]) for m in build_messages(payload.question, verified, history)]
        answer = []
        try:
            async for ev in eng.chat.stream(messages):
                if ev.type == "token":
                    answer.append(ev.data)
                    yield _sse({"type": "token", "token": ev.data})
                elif ev.type == "provider":
                    yield _sse({"type": "provider", **ev.data})
        except ProviderError as err:
            logger.error("LLM failed: %s (%s)", err.kind, err.status)
            yield _sse({"type": "error", "error": err.message})
            return
        text = "".join(answer)
        v = validate_answer(text, citations, set(manifest["files"]))
        apply_validation(citations, v)
        yield _sse({"type": "validation", **v.to_dict(), "citations": citations})
        yield _sse({"type": "done"})

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ------------------------------------------------------------------------ source / architecture ----
MAX_FILE_VIEW_LINES = 3000


@app.get("/repos/{repo_id}/file", dependencies=[Depends(require_engine_key)])
async def get_file(repo_id: str, path: str = Query(max_length=1000), start: int = 1, end: Optional[int] = None):
    manifest = repo_or_404(repo_id)
    if path not in manifest["files"]:
        raise HTTPException(status_code=404, detail="File is not part of the indexed repository.")
    try:
        text = get_engine().store.read_source(repo_id, path, manifest)
    except (FileNotFoundError, PermissionError):
        raise HTTPException(status_code=404, detail="File is not part of the indexed repository.") from None
    lines = text.splitlines()
    total = len(lines)
    start = max(1, start)
    end = min(total, end or total, start + MAX_FILE_VIEW_LINES - 1)
    if start > max(total, 1):
        raise HTTPException(status_code=416, detail="Line range is outside the file.")
    return {"path": path, "language": manifest["files"][path]["language"], "total_lines": total,
            "start": start, "end": end, "lines": lines[start - 1:end]}


@app.get("/repos/{repo_id}/architecture", dependencies=[Depends(require_engine_key)])
async def architecture(repo_id: str):
    manifest = repo_or_404(repo_id)
    graph = get_engine().store.load_graph(repo_id) or {}
    return {"graph": graph, "indexed_at": manifest["indexed_at"], "embedding_model": manifest["embedding_model"]}


@app.get("/repos/{repo_id}/symbols", dependencies=[Depends(require_engine_key)])
async def symbols(repo_id: str, q: str = Query(default="", max_length=200), limit: int = Query(default=50, le=200)):
    repo_or_404(repo_id)
    graph = get_engine().store.load_graph(repo_id) or {"files": []}
    ql = q.lower()
    out = []
    for n in graph["files"]:
        if ql and ql in n["path"].lower():
            out.append({"kind": "file", "value": n["path"], "file": n["path"], "line": 1})
        for r in n["routes"]:
            label = f"{r['method']} {r['path']}"
            if not ql or ql in label.lower():
                out.append({"kind": "route", "value": label, "file": n["path"], "line": r["start_line"]})
        for s in n["symbols"]:
            if s["kind"] in ("segment",):
                continue
            if not ql or ql in s["name"].lower():
                out.append({"kind": "symbol", "value": s["name"], "symbol_kind": s["kind"], "file": n["path"],
                            "line": s["start_line"], "parent": s["parent"]})
    out.sort(key=lambda x: (x["value"].lower() != ql, not x["value"].lower().startswith(ql), len(x["value"])))
    return {"results": out[:limit]}


class ImpactRequest(BaseModel):
    kind: Literal["file", "symbol", "route"]
    target: str = Field(min_length=1, max_length=500)
    file: Optional[str] = Field(default=None, max_length=1000)


@app.post("/repos/{repo_id}/impact", dependencies=[Depends(require_engine_key)])
async def impact(repo_id: str, req: ImpactRequest):
    manifest = repo_or_404(repo_id)
    eng = get_engine()
    graph = eng.store.load_graph(repo_id)
    if not graph:
        raise HTTPException(status_code=404, detail="No structure graph for this repository; re-index it.")
    cache: dict[str, str] = {}

    def read(p: str) -> str:
        if p not in cache:
            try:
                cache[p] = eng.store.read_source(repo_id, p, manifest)
            except (FileNotFoundError, PermissionError):
                cache[p] = ""
        return cache[p]
    try:
        return await run_in_threadpool(impact_analysis, graph, read, req.kind, req.target, req.file)
    except KeyError:
        raise HTTPException(status_code=404, detail=f"{req.kind} '{req.target}' was not found in the index.") from None


if __name__ == "__main__":
    import uvicorn
    port = int(os.getenv("PYTHON_PORT", "8000"))
    host = os.getenv("ENGINE_HOST", "127.0.0.1")
    logger.info("Starting engine on %s:%d", host, port)
    uvicorn.run("main:app", host=host, port=port, reload=os.getenv("ENGINE_RELOAD", "false").lower() == "true")
