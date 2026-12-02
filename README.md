# RepoReader

Ask questions about a GitHub repository and get answers that cite the exact files and lines they are based on,
plus an architecture map and change-impact analysis built from the parsed code.

RepoReader is a retrieval-augmented generation (RAG) system specialised for source code:

- **Code-aware indexing**: Python is parsed with `ast`, JavaScript/JSX/TypeScript/TSX with tree-sitter, and the
  code is chunked along functions, classes, methods, React components and Express route registrations, with
  symbol and line metadata. Other languages fall back to line windows.
- **Hybrid retrieval**: dense vectors + code-aware BM25 + exact symbol/path matches, fused with Reciprocal Rank
  Fusion, then a bounded reranking step (local cross-encoder or NVIDIA `nemotron-3.5-rerank-8b`).
- **Grounded answers**: the model may cite only numbered sources (`[S2]`). The backend builds every citation from
  verified chunk metadata (the path exists in the index, the line range is in bounds, and the content hash matches
  those exact lines), flags invalid markers and unindexed paths, and supports an explicit "insufficient context"
  abstention.
- **Evaluation**: a reproducible harness with 57 hand-labelled questions over 4 pinned repositories measures
  Recall@K, Precision@K, MRR, nDCG, context recall, citation validity, faithfulness (automated judge) and
  abstention, against the frozen pre-upgrade baseline.
- **Security**: JWT sessions, per-user ownership on every route, an authenticated internal engine, SSRF-safe
  downloads, zip-slip and zip-bomb protection, secret filtering and redaction before anything is stored or sent
  to a model, prompt-injection mitigations, and rate limits.

> **Privacy:** with `ALLOW_HOSTED_INFERENCE=true`, each question and the snippets retrieved for it (after secret
> redaction) are sent to NVIDIA's hosted API, and with `EMBEDDING_PROVIDER=nvidia` so are all indexed chunks.
> RepoReader is **not** fully local in that mode. With `ALLOW_HOSTED_INFERENCE=false` (the default), hosted
> models are refused at startup and no repository content leaves the machine. Use a local LLM (e.g. Ollama) with
> local embeddings and reranking.

---

## Architecture

```
 Browser (React/Vite)                     Express API (:5000)                      AI engine (FastAPI, 127.0.0.1:8000)
 ───────────────────                      ─────────────────────                    ─────────────────────────────────
 Ask / Architecture / Impact  ── JWT ──▶  auth, ownership, rate limits   ── X-Engine-Key ──▶ indexing jobs, retrieval,
 Source viewer (exact lines)  ◀─ SSE ───  chat history (MongoDB)         ◀── SSE ────────── grounded generation,
                                          engine proxy routes            ◀── callbacks ──── graph / impact / files
                                                                                                │
                                         ┌──────────────────────────────────────────────────────┼───────────────────┐
                                         ▼                         ▼                            ▼                   ▼
                                  Qdrant (vectors,          engine/data/repos/<id>     NVIDIA NIM (optional)   local models
                                  1 collection per          manifest · graph ·          chat · embed · rerank   MiniLM embed +
                                  repo × embed model)       chunks · redacted sources                          cross-encoder
```

### Indexing flow (`POST /api/repos/index`, `POST /api/repos/:id/sync`)

1. Express validates the URL (`https://github.com/<owner>/<repo>[/tree/<ref>]` only), stores the repo as INDEXING
   and calls the engine with the shared key.
2. The engine job (one bounded worker, one job per repo at a time) downloads the archive from an allow-listed GitHub
   host (redirects re-checked), extracts with size/count/path checks, and walks the tree.
3. **Filter**: dependency and build directories, binaries, minified bundles, lockfiles, README/changelog prose, and
   sensitive files (`.env*`, keys, certificates, credential files) are skipped.
4. **Redact**: hardcoded secrets (AWS/GitHub/NVIDIA/OpenAI/Stripe/Slack keys, JWTs, private-key blocks, URL
   passwords, `password = "…"` style literals) are replaced in place. Line numbers are preserved.
5. **Parse + chunk** (`engine/indexing/`): symbols, imports, calls, HTTP routes, DB models, HTTP client calls and entry
   points are extracted. Chunks follow structure, and every chunk is exactly lines `[start, end]` of the file.
6. **Incremental**: files are fingerprinted by SHA-256 of their raw content plus a pipeline version. Unchanged
   files are skipped entirely (no redaction, parsing, chunking, embedding or upload). For changed files, chunks whose
   embedded text is unchanged reuse their stored vector (`emb_sha`), so only new text is embedded. New points are
   upserted before stale ones are deleted, so the previous index stays queryable during a sync. Point ids are
   deterministic and deletion keeps only the new ids, so retries and interrupted runs leave no duplicates or orphans.
   Changing the embedding model or settings rebuilds into a **new** collection, dropping the old one only after success.
7. Progress (`downloading → extracting → scanning → parsing → embedding n/N with ETA → storing`) is posted to
   Express (one atomic update per tick) and shown as a stage stepper; per-stage timings are stored with each run.

### Question flow (`POST /api/chats/:sessionId/query`)

1. Express checks session ownership, question length (≤ 2,000 chars) and the per-user rate limit, then relays an SSE
   stream from the engine. If the browser disconnects, the engine/LLM call is aborted.
2. **Retrieve**: query embedding → Qdrant (filtered by `repo_id`) ∥ BM25 ∥ exact symbol/path matches → RRF →
   top 30 reranked → context selection under a chunk/char/per-file budget. Short referential follow-ups ("what calls
   it?") are expanded with the previous question.
3. **Verify** each context chunk against the stored source (path in manifest, line bounds, content hash).
4. **Generate** with sources wrapped as untrusted `<source id="S1" path=… lines=…>` blocks. The primary model streams.
   If it fails before the first token, the fallback model answers and the UI says so.
5. **Validate** the answer: markers → citations, invalid markers, unindexed path mentions, uncited answers,
   abstention. SSE events: `retrieval`, `citations`, `provider`, `token`…, `validation`, `done` | `error`.

### Architecture map and impact analysis

Both are computed from the parsed structure, with no LLM involvement:

- **Architecture**: module graph (static import edges plus HTTP-call→route edges matched by URL pattern), entry
  points, API routes with their callers, data models, and a per-file inspector (symbols, imports, importers, outgoing
  calls). Clicking anything opens the exact source lines.
- **Impact**: for a symbol, route or file, it lists direct dependents (static imports, matched API callers,
  same-file uses), possibly affected code (transitive importers, name matches), API consumers, models and tests,
  each labelled `static`, `route match` or `name match`, with a list of limitations. It is a static analysis aid,
  not a guarantee.

---

## Models and providers

| Role | Default | Alternatives (env) |
|---|---|---|
| Answer generation | `nvidia/nemotron-3.5-super-vl-120b-a12b` at `https://integrate.api.nvidia.com/v1` (`/chat/completions`, streaming) | any OpenAI-compatible endpoint (`LLM_API_BASE_URL`, `LLM_MODEL`) |
| Generation fallback | `nvidia/nemotron-3.5-lightning-30b-a3b` (same endpoint) | another provider, e.g. Ollama (`LLM_FALLBACK_*`) |
| Embeddings | local `sentence-transformers/all-MiniLM-L6-v2` (384-d, CPU) | `EMBEDDING_PROVIDER=nvidia` → `nvidia/nemotron-3.5-embed-1b` at `/v1/embeddings` (2048-d, `input_type` = `passage` for chunks, `query` for questions) |
| Reranking | local `cross-encoder/ms-marco-MiniLM-L-6-v2` | `RERANK_PROVIDER=nvidia` → `nvidia/nemotron-3.5-rerank-8b` at `https://ai.api.nvidia.com/v1/retrieval/nvidia/nemotron-3.5-rerank-8b/reranking` (falls back to the local cross-encoder) |
| Eval judge | `nvidia/nemotron-3-ultra-550b-a55b` (different from the generator) | `JUDGE_MODEL` |

All NVIDIA calls are server-side (`engine/providers/`). Each call has connect/read timeouts and bounded retries with
exponential backoff and jitter on 429/5xx/timeouts, honouring `Retry-After` up to 20 s. Auth and 4xx errors are
never retried. A circuit breaker skips a failing primary for 60 s. Malformed responses, empty streams and
wrong-length embedding responses raise typed errors, and provider error bodies are never echoed (they can contain
the request). `GET /health?probe=true` reports configuration and live reachability without exposing keys.

**NVIDIA content screening.** The hosted embedding endpoint rejects a whole batch (HTTP 422, *"input rejected by
content safety screening"*) if any input is flagged; this happened on the evaluation repositories. The provider
bisects the batch to isolate the rejected chunk(s). Those chunks are stored without a vector and stay searchable
via BM25, and the count is reported (`chunksWithoutVector`) instead of failing the whole index.

Free NVIDIA endpoints are rate-limited and may change or be withdrawn. The fallback model and the local
embedding/rerank defaults keep the app usable when they are.

---

## Setup

Requirements: Node 20+ (tested on 24), Python 3.11/3.12 (tested on 3.12), Docker Desktop, and an NVIDIA API key from
https://build.nvidia.com if hosted inference is enabled.

```bash
git clone https://github.com/Bhavik-debug/RepoReader.git && cd RepoReader
cp .env.example .env        # set NVIDIA_API_KEY, AUTH_SECRET, ENGINE_API_KEY; decide ALLOW_HOSTED_INFERENCE
npm install
npm run setup               # backend + frontend deps, engine venv + requirements-dev.txt
npm run dev                 # Docker Mongo/Qdrant, engine, backend, frontend (http://localhost:$FRONTEND_PORT)
npm run health              # checks every layer incl. live provider reachability
```

The first engine start downloads the two small local models (~90 MB each) into the Hugging Face cache.

### Environment variables

See `.env.example` (it is the documented contract). The essentials:

| Variable | Purpose |
|---|---|
| `ALLOW_HOSTED_INFERENCE` | `false` (default) refuses all hosted models; `true` allows NVIDIA calls |
| `NVIDIA_API_KEY` | key for chat/embeddings/rerank (server-side only) |
| `LLM_MODEL`, `LLM_FALLBACK_MODEL`, `LLM_API_BASE_URL`, `LLM_FALLBACK_API_BASE_URL` | generation models/endpoints |
| `EMBEDDING_PROVIDER` (`local`/`nvidia`), `EMBEDDING_MODEL` | embedding model; changing it re-indexes into a new collection on the next sync |
| `LOCAL_EMBEDDING_MAX_TOKENS` (256), `EMBEDDING_CONCURRENCY` (2) | local truncation (part of the index version) and parallel hosted embedding requests |
| `RERANK_PROVIDER` (`local`/`nvidia`/`none`), `RERANK_MODEL` | reranker |
| `RETRIEVAL_TOP_K`, `CONTEXT_MAX_CHARS`, `MAX_CHUNKS_PER_FILE`, `RETRIEVAL_CANDIDATES` | context budget |
| `AUTH_SECRET` | JWT signing key (required in production; a random per-process key is used in dev) |
| `ENGINE_API_KEY` | shared secret for backend ↔ engine calls and callbacks |
| `MONGODB_URI`, `QDRANT_HOST`, `PORT`, `PYTHON_PORT`, `PYTHON_ENGINE_URL`, `BACKEND_URL`, `FRONTEND_PORT` | services |

**Upgrading an existing install:** repositories indexed before this version have no structure index. Open them and
click **Sync** (or Retry) to re-index. Old sessions are signed out once (the `x-user-id` scheme was replaced by JWT),
and old passwords keep working (they are transparently re-hashed with scrypt at the next login).

---

## Tests, lint, build, evaluation

```bash
npm test              # engine (pytest) + backend (node:test, needs local MongoDB) + frontend (node:test)
npm run lint          # ruff on the engine
npm run build         # production frontend build
npm run smoke         # live end-to-end: register → index → 3 questions (incl. one that must abstain)
npm run eval          # retrieval evaluation (baseline vs. upgraded configs) → eval/results, eval/reports
npm run eval:answers  # + answer generation and automated judge (uses NVIDIA API quota)
npm run bench         # indexing benchmark: cold / no-change sync / edit sync / full re-index per repo
```

The engine tests use a deterministic hashing embedder, in-memory Qdrant and mocked HTTP transports, so they need no
network. Live NVIDIA behaviour is covered by `npm run smoke`, `npm run health` and the evaluation runs.

### Results (full analysis in [`docs/EVALUATION.md`](docs/EVALUATION.md))

57 hand-labelled questions over 4 pinned repos (2 held out from all design decisions). Every config gets the same
4-chunk context budget as the baseline.

| | baseline (as shipped) | default (local only) | hosted on (NVIDIA rerank + local fallback) |
|---|---|---|---|
| retrieval MRR / Recall@1 | 0.843 / 0.642 | **0.928 / 0.740** | **0.961 / 0.809** |
| context recall | 0.887 | 0.917 | 0.946 |
| context text per answer | 5,694 chars | 4,658 chars | 4,603 chars |
| citations valid / grounded in retrieved lines | 96.0% / 91.5% | **100% / 100%** (enforced by the backend) | 100% / 100% |
| unsupported claims (automated judge, spot-checked by hand) | 6.6% (baseline model) | **1.8%** (`super-vl-120b`) | – |

Where it did not help, and why (also in the report): faithfulness with the *same* LLM is unchanged (the gain comes
from moving to `super-vl-120b`); call-flow questions need more than 4 chunks; NVIDIA's hosted reranker and
embedder reject many requests over ordinary code via content screening (handled by fallbacks, and reported);
NVIDIA embeddings add nothing inside the hybrid pipeline, so local embeddings remain the default.
**Correction:** an earlier version of this report measured the NVIDIA reranker without its fallback, and 36 of 57
queries were silently un-reranked. See the correction note in the evaluation doc.

### Indexing performance (full report in [`docs/PERFORMANCE.md`](docs/PERFORMANCE.md))

Profiled first: embedding is ~98% of a cold index on CPU, and everything else is negligible. Measured on Flask
(213 files, 1,155 chunks), baseline → current default:

| scenario | before | after |
|---|---|---|
| cold index | 75.8–81.7 s | **37.0 s** (256-token truncation, validated for no retrieval regression) |
| re-sync, no changes | 0.69–0.71 s | **0.25 s** (raw-content fingerprint: nothing redacted, parsed or embedded) |
| sync after editing 3 files | 1.25–1.29 s, 8 chunks embedded | **0.37 s, 4 embedded** (chunk-level vector reuse) |
| forced full re-index | 75.7–82.6 s | **2.8 s, 0 embedded** (vectors reused by content hash) |
| peak memory | ~1.7 GB | ~1.0 GB |

Reproduce with `npm run bench`. A previously indexed repository stays queryable while it syncs: new points are
written before stale ones are removed, and the manifest is the commit point.

---

## Security model

| Threat | Mitigation |
|---|---|
| Impersonation / session theft | JWT (HS256, 12 h) signed with `AUTH_SECRET`; `alg: none` and foreign keys are rejected; scrypt password hashes with constant-time comparison; legacy PBKDF2 hashes are migrated on login |
| Cross-user data access | every repo/chat/file/graph/impact route resolves the repo by `(repoId, userId)` and returns 404 otherwise; Qdrant searches are filtered by `repo_id` and results are re-checked; one collection per repo |
| Direct engine access | engine binds to 127.0.0.1, requires `X-Engine-Key` (constant-time compare), has no CORS, and disables API docs; indexing callbacks to Express require the same secret |
| SSRF / internal network access | strict GitHub URL grammar on both tiers; requests only go to an allow-list of GitHub hosts over HTTPS; redirects are followed manually and re-validated; `Authorization` is dropped on cross-host redirects |
| Malicious archives | size limits on download and extraction, a file-count limit, compression-ratio (zip bomb) check, path traversal rejection, symlinks never materialised, minified/binary files skipped |
| Arbitrary file read | the source viewer serves only paths listed in the index manifest, resolved inside the repo's storage directory |
| Secret leakage | sensitive files are never indexed; secrets in code are redacted before storage, embedding and prompting (and re-redacted when building prompts); keys never reach the frontend, logs or API responses |
| Prompt injection from repo content | sources are delimited, forged delimiters are neutralised, and the system prompt marks them as untrusted data; the model cannot create citations, since all citation metadata is backend-generated and validated |
| Abuse / cost | per-IP and per-user rate limits (auth, indexing, questions); body size limit; question length limit; bounded retries; LLM calls aborted on client disconnect |

Known gaps: the JWT is kept in `sessionStorage` (readable by XSS; an httpOnly cookie plus CSRF protection would be
stronger); rate limits are in-memory (single instance); secret redaction is pattern-based and cannot be complete;
prompt-injection defences reduce risk but cannot eliminate it.

---

## Project layout

```
engine/
  config.py                 env-driven settings (+ public, key-free view for /health)
  providers/                base.py (errors, retries, breaker, policy) · llm.py · embeddings.py · rerank.py
  indexing/                 file_filter · redact · parsers (ast / tree-sitter) · chunker · graph · store · pipeline
  retrieval/                lexical (BM25 + exact) · fusion (RRF, context selection) · retriever
  answer/                   prompt (untrusted sources) · citations (validation)
  evaluation/               run · metrics · judge · pipelines (frozen baseline) · new_pipelines · report · fixtures
  main.py                   FastAPI service · vector_db.py · downloader.py
  tests/                    pytest suite
backend/   app.js (routes) · server.js (boot) · lib/{auth,security,engine}.js · models/ · test/
frontend/  src/App.jsx · src/components/* · src/lib/{api,sse,answer,graphLayout}.js · test/
eval/      fixtures.json · dataset/questions.json · results/*.json · reports/*.md
docs/      BASELINE.md (pre-upgrade state) · EVALUATION.md (results and analysis)
```

---

## Troubleshooting

| Symptom | Fix |
|---|---|
| `npm run health`: engine `degraded` with a provider error | `ALLOW_HOSTED_INFERENCE=false` while an NVIDIA model is configured, or `NVIDIA_API_KEY` missing; fix `.env` and restart |
| Chat: "rate limit reached" | the free NVIDIA tier is throttled; the fallback model is tried automatically; wait and resend |
| Answer says "Answered by fallback model" | the primary model failed or is rate-limited; check `npm run health` |
| Repo opens with "This repository has no index" | indexed by an older version or the engine data was removed; click **Sync** |
| Engine prints `Qdrant: unreachable` at startup | Qdrant is still loading collections after a Docker restart; it recovers on its own, or check `docker compose ps` |
| Windows: `An Application Control policy has blocked this file` (torch/sklearn DLL) | Smart App Control checks new DLLs on first load; run the command again (it passed on retry here) |
| Indexing failed: "not found on GitHub" | wrong URL/branch, or the repo is private (add a token in the sidebar) |
| `EADDRINUSE` | `npm run stop`, or change the ports in `.env` |
| Engine uses too much RAM | the local models need ~1.5 GB; use `EMBEDDING_PROVIDER=nvidia` / `RERANK_PROVIDER=nvidia` to offload |
