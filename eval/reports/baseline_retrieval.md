# RepoReader RAG evaluation — 2026-11-28T09:16:15+00:00

Dataset: `eval\dataset\questions.json` · answers generated: **False** · judge: **none**

File-level relevance: a chunk ranking is collapsed to the ordered list of unique files. `ctx recall` = share of expected files present in the chunks actually placed in the LLM prompt. `symbol cov` = share of expected identifiers present in that context.

## Retrieval summary (answerable questions)

| config | R@1 | R@3 | R@5 | P@3 | MRR | nDCG@5 | ctx recall | symbol cov | retrieve s/q |
|---|---|---|---|---|---|---|---|---|---|
| `legacy_vector` | 0.569 | 0.809 | 0.931 | 0.405 | 0.780 | 0.782 | 0.740 | 0.721 | 0.012 |
| `legacy_vector_rerank` | 0.642 | 0.877 | 0.946 | 0.451 | 0.843 | 0.852 | 0.887 | 0.895 | 2.375 |

## Recall@5 / context recall by category

| category | n | `legacy_vector` | `legacy_vector_rerank` |
|---|---|---|---|
| api_flow | 3 | 1.000 / 1.000 | 1.000 / 1.000 |
| architecture | 2 | 1.000 / 1.000 | 1.000 / 1.000 |
| call_flow | 2 | 0.750 / 0.125 | 0.625 / 0.625 |
| confusable | 6 | 0.833 / 0.667 | 0.833 / 0.833 |
| db_model | 3 | 1.000 / 0.833 | 1.000 / 1.000 |
| multi_file | 7 | 0.857 / 0.571 | 0.857 / 0.571 |
| single_file | 17 | 0.941 / 0.765 | 1.000 / 1.000 |
| symbol_lookup | 11 | 1.000 / 0.818 | 1.000 / 0.909 |

## Per-question failure analysis

Questions where the expected files were not all in the LLM context, per config.

### `legacy_vector` — 16 incomplete-context questions

- **rr-db-02** (db_model) _Where is the ChatSession model used?_ — missing: `backend/models/ChatSession.js`; context: `backend/server.js`, `backend/check_db.js`, `frontend/src/index.css`, `DEMO.md`
- **rr-llm-02** (symbol_lookup) _How are LLM provider errors converted into user-facing messages?_ — missing: `engine/main.py`; context: `scripts/health.js`, `DEMO.md`, `frontend/src/App.jsx`, `engine/downloader.py`
- **rr-fe-02** (single_file) _How does the frontend poll for repository indexing status?_ — missing: `frontend/src/App.jsx`; context: `backend/server.js`, `backend/models/Repository.js`
- **rr-arch-03** (call_flow) _What happens after run_indexing_pipeline is called?_ — missing: `engine/chunker.py`, `engine/downloader.py`, `engine/vector_db.py`; context: `DEMO.md`, `engine/main.py`
- **rr-conf-01** (confusable) _Where is the backend's parseGithubUrl function and what does it return?_ — missing: `backend/server.js`; context: `DEMO.md`, `frontend/src/App.jsx`
- **itsd-02** (multi_file) _Which code checks that a timestamped signature has not expired, and what is raised when it has?_ — missing: `src/itsdangerous/exc.py`; context: `docs/timed.rst`, `src/itsdangerous/timed.py`
- **itsd-04** (multi_file) _What exception is raised when a payload cannot be decoded during loading?_ — missing: `src/itsdangerous/serializer.py`; context: `src/itsdangerous/exc.py`, `src/itsdangerous/url_safe.py`, `CHANGES.rst`
- **itsd-05** (multi_file) _How is key rotation with multiple secret keys supported?_ — missing: `src/itsdangerous/serializer.py`; context: `src/itsdangerous/signer.py`, `docs/concepts.rst`
- **itsd-08** (single_file) _Where are the tests for timestamp signature expiry?_ — missing: `tests/test_itsdangerous/test_timed.py`; context: `docs/timed.rst`, `src/itsdangerous/timed.py`
- **cors-01** (symbol_lookup) _How does this library decide whether a request origin is allowed? Which function handles it?_ — missing: `lib/index.js`; context: `test/test.js`
- **cors-02** (single_file) _What happens on a preflight OPTIONS request, and what does the preflightContinue option do?_ — missing: `lib/index.js`; context: `test/test.js`
- **flask-02** (confusable) _Where is add_url_rule implemented for the application object itself?_ — missing: `src/flask/sansio/app.py`; context: `src/flask/sansio/scaffold.py`, `docs/config.rst`
- **flask-04** (call_flow) _What happens inside full_dispatch_request when a request is handled?_ — missing: `src/flask/app.py`; context: `docs/reqcontext.rst`, `docs/lifecycle.rst`, `docs/config.rst`
- **flask-05** (multi_file) _How are blueprints registered on an application, and how is the url_prefix applied?_ — missing: `src/flask/sansio/app.py`; context: `src/flask/sansio/blueprints.py`, `docs/blueprints.rst`, `src/flask/sansio/scaffold.py`
- **flask-06** (multi_file) _How does jsonify build a JSON response?_ — missing: `src/flask/json/__init__.py`, `src/flask/json/provider.py`; context: `docs/quickstart.rst`, `examples/javascript/js_example/views.py`, `docs/patterns/javascript.rst`
- **flask-10** (single_file) _Which tests cover blueprint URL prefixes?_ — missing: `tests/test_blueprints.py`; context: `tests/test_apps/blueprintapp/apps/admin/templates/admin/index.html`, `src/flask/sansio/blueprints.py`, `tests/test_async.py`, `docs/blueprints.rst`

### `legacy_vector_rerank` — 8 incomplete-context questions

- **rr-auth-01** (multi_file) _Where is user authentication implemented?_ — missing: `backend/models/User.js`; context: `backend/server.js`, `frontend/src/App.jsx`, `engine/main.py`
- **rr-ret-01** (multi_file) _How are retrieved chunks reranked before they are sent to the LLM?_ — missing: `engine/reranker.py`; context: `DEMO.md`, `engine/main.py`
- **rr-arch-03** (call_flow) _What happens after run_indexing_pipeline is called?_ — missing: `engine/chunker.py`, `engine/downloader.py`, `engine/vector_db.py`; context: `engine/main.py`, `DEMO.md`
- **itsd-05** (multi_file) _How is key rotation with multiple secret keys supported?_ — missing: `src/itsdangerous/serializer.py`; context: `src/itsdangerous/signer.py`, `docs/concepts.rst`
- **flask-02** (confusable) _Where is add_url_rule implemented for the application object itself?_ — missing: `src/flask/sansio/app.py`; context: `src/flask/sansio/scaffold.py`, `docs/api.rst`
- **flask-05** (multi_file) _How are blueprints registered on an application, and how is the url_prefix applied?_ — missing: `src/flask/sansio/app.py`; context: `src/flask/sansio/blueprints.py`, `docs/blueprints.rst`
- **flask-06** (multi_file) _How does jsonify build a JSON response?_ — missing: `src/flask/json/__init__.py`, `src/flask/json/provider.py`; context: `docs/patterns/javascript.rst`, `docs/testing.rst`, `docs/quickstart.rst`, `src/flask/wrappers.py`
- **flask-07** (symbol_lookup) _Where is the flask run CLI command implemented?_ — missing: `src/flask/cli.py`; context: `docs/cli.rst`, `docs/server.rst`

## Per-question delta: `legacy_vector_rerank` vs `legacy_vector` (context recall)

- Improved (11): rr-db-02 (+0.50), rr-llm-02 (+1.00), rr-fe-02 (+1.00), rr-conf-01 (+1.00), itsd-02 (+0.50), itsd-04 (+0.50), itsd-08 (+1.00), cors-01 (+1.00), cors-02 (+1.00), flask-04 (+1.00), flask-10 (+1.00)
- Regressed (3): rr-auth-01 (-0.50), rr-ret-01 (-0.50), flask-07 (-1.00)

