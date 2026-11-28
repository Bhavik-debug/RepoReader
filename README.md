# RepoReader

[![Build Status](https://img.shields.io/badge/build-passing-brightgreen.svg)](#)
[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](#)
[![Stars](https://img.shields.io/badge/stars-%E2%98%85%E2%98%85%E2%98%85%E2%98%85%E2%98%85-yellow.svg)](#)

> **A local-first, zero-overhead Codebase RAG DevTool.** Index repositories locally, calculate high-performance embeddings on your machine, and chat with your codebase using state-of-the-art LLM reasoning with exact file citations.

---

## 🎯 Local Interview Demo

Everything below runs on your own machine using **only free resources**: local MongoDB + Qdrant (Docker),
local Hugging Face embeddings + reranker (CPU), and NVIDIA's free `build.nvidia.com` API for the LLM
(free API credits, no credit card; or swap in a fully local Ollama model — see *Environment Variables*).

### Requirements

| Tool | Version used | Purpose |
|------|-------------|---------|
| Node.js | 20+ (tested on 24) | Express backend, Vite frontend, runner scripts |
| Python | 3.11 or 3.12 (tested on 3.12; **not** 3.14) | FastAPI AI engine |
| Docker Desktop | any recent | MongoDB + Qdrant containers |
| Git | any | only to clone this repo |
| NVIDIA API key | free at https://build.nvidia.com | LLM answers (`nvapi-...`) |

Internet is needed for: downloading the GitHub repo you index, and the LLM call. Embeddings/reranking/vector search are local.

### Setup (once)

```bash
git clone https://github.com/Bhavik-debug/RepoReader.git
cd RepoReader

# 1. Root .env (all three services read THIS file)
cp .env.example .env         # then put your NVIDIA key in LLM_API_KEY

# 2. Install everything (backend + frontend npm deps, Python venv + requirements)
npm install
npm run setup
#   equivalent, by hand:
#   npm install --prefix backend && npm install --prefix frontend
#   cd engine && python -m venv venv && venv\Scripts\python -m pip install -r requirements.txt
```

First engine start downloads two small models into the Hugging Face cache (~90 MB each):
`sentence-transformers/all-MiniLM-L6-v2` and `cross-encoder/ms-marco-MiniLM-L-6-v2`. Do this **before** the interview.

### Environment Variables (root `.env`)

| Variable | Local demo value | Notes |
|----------|------------------|-------|
| `PORT` | `5000` | Express backend port |
| `MONGODB_URI` | `mongodb://localhost:27017/reporeader` | Docker Mongo (an Atlas free-tier URI also works) |
| `PYTHON_PORT` / `PYTHON_ENGINE_URL` | `8000` / `http://localhost:8000` | Engine port and where Express finds it (must match) |
| `BACKEND_URL` | `http://localhost:5000` | Where the engine sends the "indexing done" callback |
| `QDRANT_HOST` / `QDRANT_API_KEY` | `http://localhost:6333` / empty | Docker Qdrant. `:memory:` = no Docker, index lost on restart |
| `HF_EMBEDDING_MODEL` | `sentence-transformers/all-MiniLM-L6-v2` | Local, 384-dim |
| `RERANK_MODEL` | `cross-encoder/ms-marco-MiniLM-L-6-v2` | Local reranker; empty string disables |
| `RETRIEVAL_CANDIDATES` / `RETRIEVAL_TOP_K` | `25` / `4` | Vector hits fetched → chunks kept after reranking |
| `LLM_API_BASE_URL` | `https://integrate.api.nvidia.com/v1` | Any OpenAI-compatible endpoint |
| `LLM_API_KEY` | `nvapi-...` | **never commit this** |
| `LLM_MODEL` | `nvidia/nemotron-3.5-lightning-30b-a3b` | |
| `LLM_TEMPERATURE` / `LLM_MAX_TOKENS` | `0.2` / `2048` | |
| `LLM_ENABLE_THINKING` | `false` | nemotron "thinking" phase; slower, hidden from UI |
| `LLM_SYSTEM_ROLE_SUPPORTED` | `true` | set `false` for models without a system role |
| `FRONTEND_PORT` | `3000` | Vite dev server |
| `GITHUB_TOKEN` | empty | optional; only for private repos / rate limits. An **expired** token breaks public repos too — leave empty if unsure |

**Fully offline LLM alternative (Ollama):** install Ollama, run `ollama pull qwen2.5-coder:3b`, then set
`LLM_API_BASE_URL=http://localhost:11434/v1`, `LLM_API_KEY=ollama`, `LLM_MODEL=qwen2.5-coder:3b`. No code changes needed.

> If ports 3000 or 8000 are busy on your machine, just change `FRONTEND_PORT`, `PYTHON_PORT` **and** `PYTHON_ENGINE_URL` in `.env`.

### Start

```bash
npm run dev
```

That runs `docker compose up -d` (Mongo + Qdrant), stops any engine/backend/frontend left over from a previous
`npm run dev` (so a stale process can never cause `EADDRINUSE`), and then starts, in one terminal with
colour-coded prefixes: the Python engine, the Express backend and the Vite frontend. Wait until you see
`[engine] Embedding model loaded and ready.` and `[engine] Qdrant: connected ...` (10–40 s: torch import + model load).
Models are loaded from the local Hugging Face cache, so after the first run the engine starts without internet.

`npm run stop` stops the three dev processes (Docker containers keep running; `docker compose down` stops those).

Then open **http://localhost:3000** (or your `FRONTEND_PORT`).

Manual equivalent (three terminals):

```bash
docker compose up -d
# Terminal 1
cd engine && venv\Scripts\python main.py
# Terminal 2
cd backend && node server.js
# Terminal 3
cd frontend && npx vite
```

### Verify before the interview

```bash
npm run health    # checks Qdrant, engine (embeddings+reranker), backend (Mongo), frontend, and the LLM key
npm run smoke     # full pipeline without the browser: index expressjs/cors and ask 3 questions over SSE
```

### Test in the UI

1. **Register** any username/password (stored in local Mongo), then **Login**.
2. Paste `https://github.com/expressjs/cors` → **Ingest Codebase**. Status goes INDEXING → READY in ~5 s (33 chunks). A `.../tree/<branch>` URL indexes that branch.
3. Ask:
   - *How does this library decide whether a request origin is allowed? Which function handles it?* → cites `lib/index.js` (`isOriginAllowed`)
   - *What happens on a preflight OPTIONS request, and what does the preflightContinue option do?* → cites `lib/index.js` + `test/test.js`
   - *What does the test suite check regarding the credentials option?* → cites `test/test.js`
4. Click a citation chip to open the exact code lines in the side drawer.

Other small repos that index in seconds: `https://github.com/sindresorhus/p-limit`, `https://github.com/tj/commander.js` (bigger, ~1 min).

### Architecture (local)

```
React (Vite :3000)  --/api proxy-->  Express (:5000)  ------>  MongoDB (Docker :27017)
                                         |                       users, repos, chat history
                                         | /index-repo, /chat/query (SSE)
                                         v
                              Python FastAPI engine (:8000)
                                |            |             |
                     GitHub zipball   all-MiniLM-L6-v2   Qdrant (Docker :6333)
                     -> chunker       384-d embeddings   1 collection per repo/user
                                             |
                                 top-25 by cosine -> cross-encoder rerank -> top-4
                                             |
                                             v
                          OpenAI-compatible LLM (NVIDIA nemotron, or Ollama)
                                    streamed tokens + citations
```

### Troubleshooting

| Symptom | Fix |
|---------|-----|
| Engine/frontend process disappears, or Windows says low memory | The engine needs ~1.5 GB RAM (torch + 2 models). Stop other Docker projects first: `docker stop $(docker ps -q)` then `docker compose up -d` here, and close spare browser tabs. Check with `npm run health`. |
| `npm run health` says Qdrant/Mongo down | Docker Desktop not running → start it, then `docker compose up -d` |
| Engine exits with `ModuleNotFoundError` | venv not created with Python 3.11/3.12 → `cd engine && py -3.12 -m venv venv && venv\Scripts\python -m pip install -r requirements.txt` |
| Engine stuck at "Loading local Hugging Face model" | first run downloads ~90 MB; needs internet once |
| Frontend: "Database unavailable" | Mongo container down (see first row) |
| Repo shows **Ingestion Failed** | The reason is shown in the chat panel with a **Retry Indexing** button: "not found" = wrong URL/branch or private repo (private needs a valid `GITHUB_TOKEN`); "Could not reach github.com" = no internet/DNS at that moment (the engine already retried 3×) — reconnect and click Retry; "rate limit" = only hits the private-repo API fallback, public repos use the unlimited archive URL; expired token → leave `GITHUB_TOKEN` empty. |
| Repo stuck on **Indexing** | The engine was restarted mid-index. Restarting the backend marks it failed automatically; otherwise it becomes retryable after 10 min — click Retry. |
| Chat shows `❌ Error: LLM model ... is not available` | model retired/renamed at the provider → pick another in `LLM_MODEL` (check https://build.nvidia.com) |
| Chat shows `❌ Error: LLM provider rejected the API key` | `LLM_API_KEY` wrong/expired |
| Chat shows `... rate limit reached` | free tier throttled → wait a few seconds and resend |
| Chat shows `This repository has no vector index` | Qdrant data was wiped (e.g. `:memory:` mode + engine restart) → index the repo again |
| `EADDRINUSE` / "Port … is already in use" | `npm run dev` frees ports held by a previous run of *this* project automatically. If it reports the port is used by another program, change `FRONTEND_PORT` / `PORT` / `PYTHON_PORT`+`PYTHON_ENGINE_URL` in `.env` |
| `npm run health` says LLM API timed out but everything else is OK | Internet/provider unreachable at that moment (the local stack is fine). Retry, or switch to Ollama (see *Environment Variables*). |
| Answers are slow to start | NVIDIA free tier latency varies (2–10 s to first token is normal); switch to Ollama for fully local |

---

## 📖 Project Overview & The "Why"

Onboarding to a large, unfamiliar codebase is one of the most time-consuming bottlenecks in modern software engineering. Traditional approaches involve hours of manual code tracing, parsing complex dependency graphs, and reading outdated documentation.

**RepoReader** solves this by providing a RAG (Retrieval-Augmented Generation) DevTool. Developers paste any public GitHub repository URL, and the system instantly clones the codebase, filters out non-code noise, partitions code files into semantic chunks, and vectorizes them locally. The user is then provided with a premium chat interface to interact with the codebase, query architectural decisions, trace function executions, and generate new, context-aware features with precise source file citations.

---

## 🏗️ System Architecture

Below is the execution flow and component interaction topology of RepoReader:

```
             ┌────────────────────────────────────────────────────────┐
             │                   React.js Frontend                    │
             └──────────────────────────┬─────────────────────────────┘
                                        │
                         HTTP Requests  │  SSE (Server-Sent Events)
                         & user context │  Dialogue / Citations
                                        ▼
             ┌────────────────────────────────────────────────────────┐
             │                Node.js Express Gateway                 │
             └──────────────────────────┬─────────────────────────────┘
                                        │
                       Database Queries │  FastAPI Proxy Requests
                       (Auth & Sessions)│  & RAG Pipeline Trigger
                                        ▼
                 ┌──────────────────────────────────────────────┐
                 │                   MongoDB                    │
                 │        (User, Session & Chat History)        │
                 └──────────────────────────────────────────────┘
                                        │
                                        │ Forwarding Requests
                                        ▼
             ┌────────────────────────────────────────────────────────┐
             │               Python FastAPI AI Engine                 │
             └──────┬───────────────────┬──────────────────────┬──────┘
                    │                   │                      │
       Download ZIP │                   │ HF Embedder          │ Semantic
       from GitHub  │                   │ (all-MiniLM-L6-v2)   │ Search
                    ▼                   ▼                      ▼
             ┌──────────────┐    ┌──────────────┐      ┌──────────────┐
             │  GitHub API  │    │ 384-d Vector │      │ Local Qdrant │
             │  (Downloader)│    │ Calculation  │      │ Vector DB    │
             └──────────────┘    └──────────────┘      └──────┬───────┘
                                                              │
                                        top-25 cosine hits    │
                                     cross-encoder rerank     │
                                     -> top-4 + prompt build  │
                                                              ▼
             ┌────────────────────────────────────────────────────────┐
             │        OpenAI-compatible LLM (NVIDIA build.nvidia.com  │
             │   nvidia/nemotron-3.5-lightning-30b-a3b, or local Ollama)│
             └────────────────────────────────────────────────────────┘
```

---

## ⚡ Core Features

- 🔒 **Multi-Tenant User Isolation**: Strict security partitioning. Codebases, Qdrant vectors, and chat history are scoped dynamically to the authenticated user's ID.
- 🚀 **Local Embedding Generation**: Utilizes Hugging Face's `all-MiniLM-L6-v2` locally to construct 384-dimensional vector representations without sending code to third-party embedding APIs.
- ⚡ **Asynchronous Ingestion Pipeline**: Code bases are downloaded and vectorized in the background, utilizing Python background workers to ensure the application remains highly responsive.
- 📂 **Exact File Citations**: Answers returned by the assistant reference the precise files, start/end lines, and matching code context, which can be viewed directly in the application's side drawer.
- 🎯 **Two-stage retrieval**: top-25 nearest chunks by cosine similarity, re-scored by a local cross-encoder (`ms-marco-MiniLM-L-6-v2`) so implementation files outrank chatty test files.
- 🤖 **Streaming answers with citations**: any OpenAI-compatible LLM (default: NVIDIA `nemotron-3.5-lightning-30b-a3b` on the free build.nvidia.com tier; or a local Ollama model) streamed token-by-token over SSE.

---

## 🛠️ Tech Stack

- **Frontend**: React.js (Vite), react-markdown for answers, Lucide Icons, Custom Premium Glassmorphic CSS Styling.
- **Backend Gateway**: Node.js, Express.js, Mongoose.
- **AI Microservice**: Python 3.12, FastAPI, Uvicorn, Pydantic, HTTPX.
- **Databases**: MongoDB (document store), Qdrant (vector search engine).
- **Machine Learning**: Hugging Face Transformers, sentence-transformers (cross-encoder reranker), PyTorch.
- **Infrastructure**: Docker Compose for MongoDB & Qdrant; `concurrently` one-command dev runner.

---

## 🚀 Setup & Environment Variables

See **Local Interview Demo** at the top of this file (`npm install && npm run setup`, root `.env`, `npm run dev`).

---

## 🔄 API Flow

### 📥 Ingestion Flow (`/api/repos/index`)
1. React Frontend sends a POST request with the repository URL to Express Backend.
2. Backend validates the URL, creates a user-scoped `repoId` (`{userId}_{owner}_{repo}`), saves a `Repository` record with status `INDEXING`, and triggers the Python AI engine's `/index-repo` endpoint.
3. Python service immediately returns a `200 Accepted` status and kicks off the indexing pipeline as an asynchronous background task.
4. Python downloader fetches `github.com/<owner>/<repo>/archive/HEAD.zip` (no API rate limit; falls back to the REST zipball with `GITHUB_TOKEN` for private repos), extracts it to a temporary directory, semantically chunks the files, constructs embeddings, and upserts them to the user-scoped Qdrant collection (`repo_{repoId}`).
5. Upon completion, Python service sends a status update callback POST to the Express Backend (`/api/repos/:repoId/callback`) which updates the MongoDB status to `READY` (or `FAILED` with a human-readable `errorMessage` shown in the UI).

### 💬 RAG Query Flow (`/api/chats/:sessionId/query`)
1. User submits a technical query from the chat input.
2. Express Backend verifies session ownership and proxies the request to the Python service's `/chat/query` endpoint.
3. Python service embeds the query (MiniLM), fetches the 25 nearest chunks from the user-scoped Qdrant collection, re-scores them with the local cross-encoder and keeps the top 4, constructs the context-augmented prompt, and streams the LLM completion back to Node.js.
4. Express Backend pipes the SSE stream back to the React client, displaying real-time text completions and references.
