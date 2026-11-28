# RepoReader — Interview Demo Script (2–5 minutes)

## Before the interview (5 min, do this once)

```bash
# free RAM first: stop unrelated Docker projects (engine needs ~1.5 GB)
docker stop $(docker ps -q)
cd RepoReader
npm run dev          # wait for "[engine] Embedding model loaded and ready." and "[engine] Qdrant: connected"
npm run health       # in a second terminal -> must print "ALL GOOD - ready to demo."
```

Then in the browser at **http://localhost:3001** (the port in `FRONTEND_PORT` of your `.env`):
register a user (e.g. `demo` / `demo1234`), log in, and **index `https://github.com/expressjs/cors` once**
so a READY repo is already there. Indexing a second repo live during the demo is a nice touch, but having
one ready removes all risk. Keep the terminal with `npm run dev` visible on a second screen if you can —
the engine logs show every pipeline step and make the explanation concrete.

If the NVIDIA API is unreachable on the day: set the Ollama values in `.env` (see README) and restart `npm run dev`.
If `npm run dev` is already running in another terminal, just run it again - it stops the old processes first.

---

## Step 1 — Start the application (skip if already running)

> "RepoReader is three services: a React frontend, an Express API, and a Python FastAPI AI engine,
> plus MongoDB and Qdrant running in Docker. `npm run dev` starts all of them."

Show `npm run health` output: every layer green, including the LLM key.

## Step 2 — Open the frontend

Open http://localhost:3001, log in.

> "Auth is deliberately simple — username/password with PBKDF2 hashes in Mongo — because the interesting
> part is that everything downstream is scoped per user: repositories, vector collections and chat history."

## Step 3 — Enter a GitHub repository

Paste a **small** public repo, e.g. `https://github.com/sindresorhus/p-limit` (or re-use `expressjs/cors`), click **Index**.

## Step 4 — Explain ingestion (while the badge goes INDEXING → READY, ~5 s)

Point at the engine terminal:

> "Express validates the URL, creates a repo record with status INDEXING and calls the engine's `/index-repo`.
> The engine responds immediately and does the work as a background task:
> 1. downloads the repo as a **zip archive** from github.com — no `git clone`, no history, no API rate limit for public repos, so it's fast and stateless;
> 2. walks the tree with a **noise filter** — skips `node_modules`, `dist`, `.git`, lockfiles, binaries, images, files over 512 KB;
> 3. **chunks** every source file into ~1500-character windows with 300 characters of overlap, cut on line boundaries so each chunk carries exact `start_line`/`end_line`;
> 4. embeds `File: <path>\n<code>` with **all-MiniLM-L6-v2** locally on CPU — 384-dim vectors, nothing leaves the machine;
> 5. upserts vectors + metadata into a per-user **Qdrant** collection in batches of 100;
> 6. POSTs a callback to Express, which flips the status to READY — the UI polls every 5 s and unlocks the chat."

## Step 5 — Ask a question

For `expressjs/cors`:

> **How does this library decide whether a request origin is allowed? Which function handles it?**

Tokens stream in within ~2–3 s. The answer names `isOriginAllowed` in `lib/index.js` with line numbers.

## Step 6 — Explain retrieval (while it streams)

> "The question is embedded with the same MiniLM model. Qdrant returns the **25 nearest chunks** by cosine
> similarity. A bi-encoder alone is not precise enough for code — test files full of English sentences like
> *'should allow origin'* out-score the real implementation — so a second stage re-scores those 25 candidates
> with a local **cross-encoder** (`ms-marco-MiniLM-L-6-v2`), which reads the question and the chunk together.
> The top 4 go into the prompt as numbered citations with file path and line range. The engine streams the
> LLM's tokens over **Server-Sent Events**, Express pipes the stream through to the browser and, when it ends,
> saves the Q&A plus citations to Mongo so the next question has conversation history."

## Step 7 — Show the generated answer

Click a citation chip → the side drawer shows the exact code lines that were retrieved.

> "Every claim maps back to real lines in the repo; the model is instructed to cite files and line numbers and
> to say so when the snippets don't fully cover the question, rather than inventing."

## Step 8 — Ask another question (different part of the repo)

> **What happens on a preflight OPTIONS request, and what does the preflightContinue option do?**

Then a test-oriented one:

> **What does the test suite check regarding the credentials option?**

Optionally show error handling: index `https://github.com/nobody/does-not-exist-123` → the card turns
**Ingestion Failed** with the actual reason ("not found on GitHub") and a **Retry Indexing** button, no crash.

---

## If they ask: "How does the RAG pipeline work?"

Short version, in order:

1. **Ingest** — GitHub zipball → filter noise → line-aligned sliding-window chunks (1500 chars / 300 overlap) with path + line metadata.
2. **Embed** — local `all-MiniLM-L6-v2` (384-d, mean-pooled, L2-normalised) over `File: path + code`.
3. **Store** — Qdrant, cosine distance, one collection per `{user}_{owner}_{repo}`, payload keeps the raw chunk so no re-reading of files at query time.
4. **Retrieve** — embed the question → top-25 ANN search → **cross-encoder rerank** → top-4.
5. **Generate** — system prompt = guidelines + numbered citations; chat history appended; OpenAI-compatible streaming call (`temperature 0.2`).
6. **Deliver** — SSE events: `citations` first, then `token`s, then `done` (or `error`); Express relays and persists.

Trade-offs worth saying out loud: fixed-size chunks are simple and language-agnostic but not syntax-aware (an AST/tree-sitter chunker would be the next step); reranking costs ~1 s CPU but is the single biggest quality win; retrieval is per-question (no query rewriting with history yet).

## If they ask: "Why this embedding model / vector store / LLM?"

- **all-MiniLM-L6-v2** — 22 M parameters, 384-dim, runs in ~1 s for 100 chunks on CPU, no API cost, no data leaves the machine. Good enough as a *candidate generator*; its weakness on code is exactly why a reranker sits behind it. Upgrading to a code-specific embedder (e.g. `bge-small`, `jina-embeddings-v2-base-code`) is a one-line env change (`HF_EMBEDDING_MODEL`) plus re-index.
- **cross-encoder/ms-marco-MiniLM-L-6-v2** — small, local, free; scores (question, chunk) jointly. Measured on `expressjs/cors`: vector-only put the implementation file at rank 17–20; with reranking it's rank 1–2.
- **Qdrant** — open-source, single Docker container, native cosine search, filterable payloads, and a `:memory:` mode for tests. Was on Qdrant Cloud free tier; that cluster got suspended for inactivity, which is one reason the hosted version died — local Docker is more reliable for a demo.
- **LLM** — the engine speaks the OpenAI chat-completions protocol, so the provider is just config. Today it's NVIDIA's `nemotron-3.5-lightning-30b-a3b` on build.nvidia.com's free tier (free credits, no card, shared rate limits) because it's fast and strong at code explanation; the previous model (`gemma-2-2b-it`) was retired by the provider, which was the other reason the hosted version broke. Swapping to a fully local Ollama model (`qwen2.5-coder:3b` fits a 4 GB GPU) is three env variables.
- **MongoDB** — flexible document store for users, repos and chat transcripts with embedded citation arrays; Atlas free tier for hosting, Docker locally.

## Known limitations (be upfront if asked)

- Free LLM tier: shared rate limits, first-token latency varies 1–10 s.
- Chunking is not syntax-aware; very large repos (thousands of files) take minutes to embed on CPU.
- Auth is a demo-grade `x-user-id` header, not sessions/JWT.
- No query rewriting with chat history; follow-ups that rely on pronouns retrieve on the literal question.
