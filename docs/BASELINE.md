# Baseline report: RepoReader before the RAG upgrade

Snapshot: commit `3a3f020` on branch `feature/rag-engineering-upgrade` (the previously uncommitted local-demo
work, committed unchanged so the upgrade diff is reviewable). Everything below was observed by reading
and running that code. It is not a reconstruction.

## Features at baseline

- Register/login (username + password), list of indexed repositories per user, chat sessions with history.
- Index a public GitHub repo by URL (zip archive download, optional PAT for private repos), with a status
  badge (INDEXING / READY / FAILED) and a retry button.
- Streaming chat (SSE) with "Sources Referenced" chips; clicking one shows the retrieved chunk text.

## Architecture and request flow

```
React (Vite, :3001) --/api proxy--> Express (:5000) --HTTP--> FastAPI engine (:8001) --> Qdrant (:6333)
                                        |                          |
                                     MongoDB                  NVIDIA NIM (LLM)
```

1. `POST /api/repos/index` → Express creates a Repository doc (INDEXING) → `POST /index-repo` on the engine.
2. Engine background task: download zip → walk files (`is_valid_file`) → **1500-char sliding windows, 300
   overlap** (`chunk_file`) → MiniLM embeddings of `File: path\ncode` → Qdrant collection `repo_<repoId>`
   (dropped and rebuilt on every index) → callback `POST /api/repos/:id/callback` (unauthenticated).
3. Chat: Express loads the last 10 messages → engine `/chat/query` → embed question → Qdrant top-25 →
   cross-encoder rerank → top-4 → system prompt with numbered snippets → OpenAI-compatible streaming call →
   SSE `citations`, `token`… `done` → Express persists the turn.

## Model / provider configuration

| Role | Baseline | Where |
|---|---|---|
| LLM | `nvidia/nemotron-3.5-lightning-30b-a3b` via `https://integrate.api.nvidia.com/v1` (OpenAI SDK, `max_retries=1`) | `.env` `LLM_*` |
| Embeddings | `sentence-transformers/all-MiniLM-L6-v2` (local CPU, 384-d) | `engine/embedder.py` |
| Reranker | `cross-encoder/ms-marco-MiniLM-L-6-v2` (local CPU), 25 → 4 | `engine/reranker.py` |
| Vector DB | Qdrant (Docker) | `engine/vector_db.py` |

No fallback model, no circuit breaking, no hosted-inference policy, no input_type handling (an unused
code path could call an OpenAI-compatible embedding API with the LLM key).

## Tests, lint, build at baseline

| Check | Result |
|---|---|
| Unit/integration tests | **None existed** (only ad-hoc scripts in the git-ignored `scratch/`) |
| Python lint (`ruff`, default rules + user config) | 42 findings (unused imports/variables, missing timeouts, broad excepts) |
| Frontend build (`vite build`) | Passed |
| Retrieval evaluation | **None existed**. Built for this upgrade and run on the frozen baseline code (below) |

## Bugs and limitations found

Security
- **Authentication by `x-user-id` header**: any caller who knew a user's ObjectId could act as that user.
  The id was returned by login and stored client-side, so this was effectively a bearer secret that never expired.
- Indexing callback endpoint was unauthenticated: anyone could mark any repository READY/FAILED.
- Engine bound to `0.0.0.0` with `CORS *` and no auth: anyone on the network could index or query any repo id.
- PBKDF2 with **1,000 iterations** and non-constant-time hash comparison.
- No rate limiting, no request-size limits, no question-length limit.
- Zip extraction via `extractall` with no size/file-count limits (zip-bomb risk); `requests` followed any
  redirect; the GitHub URL regex accepted arbitrary prefixes/hosts containing `github.com/`.
- Secrets in repository files (hardcoded keys, `.pem`, `credentials.json`) were indexed and could be sent to
  the hosted LLM; only `.env*` was excluded.

RAG quality
- Fixed-size character windows split functions mid-body; no symbol/file-structure metadata.
- Pure dense retrieval (+ rerank); exact identifiers (`parseGithubUrl`) relied on MiniLM semantics.
- Citations were "every retrieved chunk", not what the answer used; the LLM wrote file/line numbers in prose
  that nothing validated.
- Re-indexing always dropped and re-embedded the whole repository.
- No measurement of retrieval or answer quality.

Reliability
- Python `BackgroundTasks` with no concurrency control (two index requests for one repo ran in parallel).
- LLM errors were classified by substring-matching the exception text.

## Baseline retrieval results (frozen pre-upgrade code)

`engine/evaluation/legacy_baseline.py` contains the baseline's file filter, chunker, embedding text and system
prompt verbatim; `legacy_vector_rerank` reproduces the baseline pipeline (25 vector candidates → cross-encoder → 4
chunks). Dataset: 57 hand-labelled questions over 4 pinned repositories (`eval/dataset/questions.json`).

| config | R@1 | R@3 | R@5 | MRR | nDCG@5 | context recall | symbol coverage |
|---|---|---|---|---|---|---|---|
| `legacy_vector` (no rerank) | 0.569 | 0.809 | 0.931 | 0.780 | 0.782 | 0.740 | 0.721 |
| `legacy_vector_rerank` (**the baseline**) | 0.642 | 0.877 | 0.946 | 0.843 | 0.852 | 0.887 | 0.895 |

Weakest categories at baseline: multi-file questions (context recall 0.571) and call-flow questions (0.625).
Full report: `eval/reports/baseline_retrieval.md`. Answer-level baseline results are in the main evaluation
report (`eval/reports/`), generated with the baseline prompt and the baseline model.
