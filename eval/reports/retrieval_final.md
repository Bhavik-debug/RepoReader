# RepoReader RAG evaluation — 2026-11-28T13:03:57+00:00

Dataset: `eval\dataset\questions.json` · answers generated: **False** · judge: **none**

File-level relevance: a chunk ranking is collapsed to the ordered list of unique files. `ctx recall` = share of expected files present in the chunks actually placed in the LLM prompt. `symbol cov` = share of expected identifiers present in that context.

## Retrieval summary (answerable questions)

| config | R@1 | R@3 | R@5 | P@3 | MRR | nDCG@5 | ctx recall | symbol cov | ctx chars | retrieve s/q | degraded q |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `legacy_vector_rerank` | 0.642 | 0.877 | 0.946 | 0.451 | 0.843 | 0.852 | 0.887 | 0.895 | 5694 | 1.885 | 0 |
| `hybrid_local_rerank` | 0.740 | 0.956 | 0.966 | 0.490 | 0.925 | 0.908 | 0.917 | 0.895 | 4686 | 2.314 | 0 |
| `hybrid_local_rerank_t256` | 0.740 | 0.975 | 0.985 | 0.497 | 0.928 | 0.917 | 0.917 | 0.895 | 4658 | 2.473 | 0 |
| `hybrid_nvidia_rerank_t256` | 0.809 | 0.975 | 0.985 | 0.503 | 0.961 | 0.938 | 0.946 | 0.895 | 4603 | 2.472 | 0 |

## MRR / context recall by repository

`reporeader` and `cors` were inspected while developing; `itsdangerous` and `flask` were not used for any design decision and act as held-out repositories.

| config | cors (n=4) | flask (n=11) | itsdangerous (n=9) | reporeader (n=27) |
|---|---|---|---|---|
| `legacy_vector_rerank` | 0.583 / 1.000 | 0.718 / 0.682 | 0.806 / 0.944 | 0.944 / 0.935 |
| `hybrid_local_rerank` | 0.750 / 1.000 | 0.833 / 0.864 | 1.000 / 1.000 | 0.963 / 0.898 |
| `hybrid_local_rerank_t256` | 0.750 / 1.000 | 0.848 / 0.864 | 1.000 / 1.000 | 0.963 / 0.898 |
| `hybrid_nvidia_rerank_t256` | 1.000 / 1.000 | 0.864 / 1.000 | 1.000 / 1.000 | 0.981 / 0.898 |

**Reranker actually used per query** (NVIDIA falls back to the local cross-encoder when the hosted endpoint rejects the request):

- `hybrid_nvidia_rerank_t256`: local:cross-encoder/ms-marco-MiniLM-L-6-v2: 38, nvidia:nvidia/nemotron-3.5-rerank-8b: 19

## Recall@5 / context recall by category

| category | n | `legacy_vector_rerank` | `hybrid_local_rerank` | `hybrid_local_rerank_t256` | `hybrid_nvidia_rerank_t256` |
|---|---|---|---|---|---|
| api_flow | 3 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| architecture | 2 | 1.000 / 1.000 | 1.000 / 0.750 | 1.000 / 0.750 | 1.000 / 0.750 |
| call_flow | 2 | 0.625 / 0.625 | 0.625 / 0.625 | 0.625 / 0.625 | 0.625 / 0.625 |
| confusable | 6 | 0.833 / 0.833 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| db_model | 3 | 1.000 / 1.000 | 1.000 / 0.833 | 1.000 / 0.833 | 1.000 / 0.833 |
| multi_file | 7 | 0.857 / 0.571 | 1.000 / 0.786 | 1.000 / 0.786 | 1.000 / 0.857 |
| single_file | 17 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| symbol_lookup | 11 | 1.000 / 0.909 | 0.909 / 0.909 | 1.000 / 0.909 | 1.000 / 1.000 |

## Per-question failure analysis

Questions where the expected files were not all in the LLM context, per config.

### `legacy_vector_rerank` — 8 incomplete-context questions

- **rr-auth-01** (multi_file) _Where is user authentication implemented?_ — missing: `backend/models/User.js`; context: `backend/server.js`, `frontend/src/App.jsx`, `engine/main.py`
- **rr-ret-01** (multi_file) _How are retrieved chunks reranked before they are sent to the LLM?_ — missing: `engine/reranker.py`; context: `DEMO.md`, `engine/main.py`
- **rr-arch-03** (call_flow) _What happens after run_indexing_pipeline is called?_ — missing: `engine/chunker.py`, `engine/downloader.py`, `engine/vector_db.py`; context: `engine/main.py`, `DEMO.md`
- **itsd-05** (multi_file) _How is key rotation with multiple secret keys supported?_ — missing: `src/itsdangerous/serializer.py`; context: `src/itsdangerous/signer.py`, `docs/concepts.rst`
- **flask-02** (confusable) _Where is add_url_rule implemented for the application object itself?_ — missing: `src/flask/sansio/app.py`; context: `src/flask/sansio/scaffold.py`, `docs/api.rst`
- **flask-05** (multi_file) _How are blueprints registered on an application, and how is the url_prefix applied?_ — missing: `src/flask/sansio/app.py`; context: `src/flask/sansio/blueprints.py`, `docs/blueprints.rst`
- **flask-06** (multi_file) _How does jsonify build a JSON response?_ — missing: `src/flask/json/__init__.py`, `src/flask/json/provider.py`; context: `docs/patterns/javascript.rst`, `docs/testing.rst`, `docs/quickstart.rst`, `src/flask/wrappers.py`
- **flask-07** (symbol_lookup) _Where is the flask run CLI command implemented?_ — missing: `src/flask/cli.py`; context: `docs/cli.rst`, `docs/server.rst`

### `hybrid_local_rerank` — 7 incomplete-context questions

- **rr-auth-01** (multi_file) _Where is user authentication implemented?_ — missing: `backend/models/User.js`; context: `backend/server.js`, `frontend/src/App.jsx`
- **rr-db-02** (db_model) _Where is the ChatSession model used?_ — missing: `backend/server.js`; context: `backend/models/ChatSession.js`, `backend/check_db.js`
- **rr-ret-01** (multi_file) _How are retrieved chunks reranked before they are sent to the LLM?_ — missing: `engine/reranker.py`; context: `engine/main.py`, `DEMO.md`
- **rr-arch-01** (architecture) _Which files should I inspect to change how source citations are shown to the user?_ — missing: `engine/main.py`; context: `DEMO.md`, `frontend/src/App.jsx`
- **rr-arch-03** (call_flow) _What happens after run_indexing_pipeline is called?_ — missing: `engine/chunker.py`, `engine/downloader.py`, `engine/vector_db.py`; context: `engine/main.py`
- **flask-05** (multi_file) _How are blueprints registered on an application, and how is the url_prefix applied?_ — missing: `src/flask/sansio/app.py`; context: `src/flask/sansio/blueprints.py`, `docs/blueprints.rst`
- **flask-07** (symbol_lookup) _Where is the flask run CLI command implemented?_ — missing: `src/flask/cli.py`; context: `docs/cli.rst`, `docs/server.rst`

### `hybrid_local_rerank_t256` — 7 incomplete-context questions

- **rr-auth-01** (multi_file) _Where is user authentication implemented?_ — missing: `backend/models/User.js`; context: `backend/server.js`, `frontend/src/App.jsx`
- **rr-db-02** (db_model) _Where is the ChatSession model used?_ — missing: `backend/server.js`; context: `backend/models/ChatSession.js`, `backend/check_db.js`
- **rr-ret-01** (multi_file) _How are retrieved chunks reranked before they are sent to the LLM?_ — missing: `engine/reranker.py`; context: `engine/main.py`, `DEMO.md`
- **rr-arch-01** (architecture) _Which files should I inspect to change how source citations are shown to the user?_ — missing: `engine/main.py`; context: `DEMO.md`, `frontend/src/App.jsx`
- **rr-arch-03** (call_flow) _What happens after run_indexing_pipeline is called?_ — missing: `engine/chunker.py`, `engine/downloader.py`, `engine/vector_db.py`; context: `engine/main.py`
- **flask-05** (multi_file) _How are blueprints registered on an application, and how is the url_prefix applied?_ — missing: `src/flask/sansio/app.py`; context: `src/flask/sansio/blueprints.py`, `docs/blueprints.rst`
- **flask-07** (symbol_lookup) _Where is the flask run CLI command implemented?_ — missing: `src/flask/cli.py`; context: `docs/cli.rst`, `docs/server.rst`

### `hybrid_nvidia_rerank_t256` — 5 incomplete-context questions

- **rr-auth-01** (multi_file) _Where is user authentication implemented?_ — missing: `backend/models/User.js`; context: `backend/server.js`, `frontend/src/App.jsx`
- **rr-db-02** (db_model) _Where is the ChatSession model used?_ — missing: `backend/server.js`; context: `backend/models/ChatSession.js`, `backend/check_db.js`
- **rr-ret-01** (multi_file) _How are retrieved chunks reranked before they are sent to the LLM?_ — missing: `engine/reranker.py`; context: `engine/main.py`, `DEMO.md`
- **rr-arch-01** (architecture) _Which files should I inspect to change how source citations are shown to the user?_ — missing: `engine/main.py`; context: `DEMO.md`, `frontend/src/App.jsx`
- **rr-arch-03** (call_flow) _What happens after run_indexing_pipeline is called?_ — missing: `engine/chunker.py`, `engine/downloader.py`, `engine/vector_db.py`; context: `engine/main.py`

## Per-question delta: `hybrid_nvidia_rerank_t256` vs `legacy_vector_rerank` (context recall)

- Improved (5): itsd-05 (+0.50), flask-02 (+1.00), flask-05 (+0.50), flask-06 (+1.00), flask-07 (+1.00)
- Regressed (2): rr-db-02 (-0.50), rr-arch-01 (-0.50)

