# RepoReader: interview demo script (5–8 minutes)

## Before the interview (once)

```bash
docker stop $(docker ps -q)   # free RAM: the engine needs ~1.5 GB for the local models
npm run dev                   # wait for "[engine] Local models ready."
npm run health                # every line OK, incl. live NVIDIA reachability
npm run smoke                 # optional: full live E2E (index cors, 3 questions, one must abstain)
```

Open the frontend (`http://localhost:<FRONTEND_PORT>`), create an account, and index
`https://github.com/expressjs/cors` (~20 s) so one repository is ready. Keep the engine terminal visible: it logs
every pipeline step and the retrieved file:line ranges, but never question text or keys.

## 1. Indexing (30 s)

Index a second repo live, e.g. `https://github.com/pallets/itsdangerous`. While the progress bar moves:

> "The engine downloads the archive from an allow-listed GitHub host, skips dependencies, binaries and credential
> files, redacts hardcoded secrets in place (line numbers preserved), parses Python with `ast` and JS/TS with
> tree-sitter, and chunks along functions, classes and route registrations. Re-syncing only re-embeds files whose
> hash changed."

## 2. Grounded answer (1–2 min)

Ask: **"How does this library decide whether a request origin is allowed? Which function handles it?"**

- Point at the `[S1]` markers: "The model can only cite numbered sources. The backend checks every source against
  the stored file (path, line bounds, content hash) and builds the citation metadata itself, so a citation can't
  point at a line that doesn't exist."
- Click a marker: the drawer shows the exact highlighted lines. Alt+←/→ moves between sources.
- "Show other retrieved snippets" separates what was cited from what was merely retrieved.

Ask: **"Which function handles Stripe payment settlement?"** It answers *"Not enough evidence in the indexed code"*.
Abstention is part of the evaluation, not a happy accident.

## 3. Architecture (1 min)

Open **Architecture**: module graph (solid = static import, dashed = HTTP call matched to a route), entry points,
routes with their callers, models. On this project's own repo it shows `frontend → backend` (fetch → Express routes)
and `backend → engine` (axios → FastAPI routes), which come from parsing, not from an LLM.

## 4. Impact analysis (1 min)

Open **Impact**, type `requireAuth` (on this repo) or `isOriginAllowed`. It shows direct dependents, possibly
affected code, API callers and tests, each with a confidence label, plus the limitations: "This is static analysis,
so dynamic dispatch isn't followed and name matches can be false positives. The UI says so."

## 5. Evaluation (1–2 min): the part that makes it engineering

Open `docs/EVALUATION.md`:

> "Before changing anything I froze the old pipeline and built a labelled set of 57 questions over 4 pinned repos,
> including confusable identifiers and unanswerable questions. Every change was measured against that baseline at
> the same context size. Two repos were never used for design decisions, so they act as a held-out check."

Walk through the summary table and one regression honestly (see the report).

## Likely questions

- **Why hybrid retrieval?** Code questions mix semantics ("where is auth handled") with exact identifiers
  (`parseGithubUrl`). BM25 with identifier splitting handles the second and vectors the first. RRF fuses ranks
  without score calibration, and the reranker fixes the ordering.
- **Why AST chunks?** Fixed windows cut functions in half and lose the symbol name. Structural chunks carry
  `symbol_name`, line range and imports, so exact-symbol lookup and citations are precise.
- **Why not trust the LLM's citations?** Models invent line numbers. Here they emit only `[S#]`, and the backend owns
  the metadata and validates it against the source.
- **What if NVIDIA is down or rate-limited?** Bounded retries with backoff and `Retry-After`, then the fallback
  model; a circuit breaker stops hammering a dead endpoint. Embedding failures degrade retrieval to lexical-only,
  and reranker failures fall back to the local cross-encoder.
- **Privacy?** Hosted inference is opt-in (`ALLOW_HOSTED_INFERENCE`). When it's on, the question and retrieved
  snippets (redacted) go to NVIDIA. The README says so plainly.

## Known limitations (say them before they're asked)

- AST parsing covers Python and JS/TS; other languages use line windows.
- Impact analysis is static and name-based beyond imports.
- The evaluation set is 57 questions labelled by one person; numbers are directional, not definitive.
- Single-instance rate limiting and an in-process job queue (no Redis by design at this scale).
