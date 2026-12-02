# RepoReader RAG evaluation — 2026-11-28T10:10:03+00:00

Dataset: `eval\dataset\questions.json` · answers generated: **False** · judge: **none**

File-level relevance: a chunk ranking is collapsed to the ordered list of unique files. `ctx recall` = share of expected files present in the chunks actually placed in the LLM prompt. `symbol cov` = share of expected identifiers present in that context.

## Retrieval summary (answerable questions)

| config | R@1 | R@3 | R@5 | P@3 | MRR | nDCG@5 | ctx recall | symbol cov | ctx chars | retrieve s/q |
|---|---|---|---|---|---|---|---|---|---|---|
| `legacy_vector` | 0.569 | 0.809 | 0.931 | 0.405 | 0.780 | 0.782 | 0.740 | 0.721 | 5534 | 0.009 |
| `legacy_vector_rerank` | 0.642 | 0.877 | 0.946 | 0.451 | 0.843 | 0.852 | 0.887 | 0.895 | 5694 | 1.64 |
| `ast_vector` | 0.711 | 0.887 | 0.971 | 0.458 | 0.886 | 0.885 | 0.858 | 0.895 | 3790 | 0.013 |
| `ast_vector_rerank` | 0.740 | 0.936 | 0.985 | 0.484 | 0.921 | 0.910 | 0.907 | 0.895 | 4654 | 1.92 |
| `lexical_only` | 0.711 | 0.936 | 0.956 | 0.464 | 0.902 | 0.880 | 0.936 | 0.907 | 4196 | 0.01 |
| `hybrid` | 0.681 | 0.946 | 0.975 | 0.477 | 0.877 | 0.885 | 0.887 | 0.907 | 4203 | 0.027 |
| `hybrid_local_rerank` | 0.740 | 0.956 | 0.966 | 0.490 | 0.925 | 0.908 | 0.917 | 0.895 | 4686 | 1.933 |
| `ast_vector_nvembed` | 0.770 | 0.936 | 0.971 | 0.484 | 0.923 | 0.908 | 0.907 | 0.872 | 4142 | 0.967 |
| `hybrid_nvembed` | 0.701 | 0.936 | 0.946 | 0.484 | 0.887 | 0.883 | 0.907 | 0.884 | 4301 | 1.053 |
| `hybrid_nvidia_rerank` | 0.760 | 0.966 | 0.975 | 0.497 | 0.925 | 0.909 | 0.907 | 0.930 | 4266 | 1.194 |
| `hybrid_nvembed_nvidia_rerank` | 0.760 | 0.936 | 0.946 | 0.497 | 0.916 | 0.898 | 0.917 | 0.919 | 4396 | 2.179 |

## MRR / context recall by repository

`reporeader` and `cors` were inspected while developing; `itsdangerous` and `flask` were not used for any design decision and act as held-out repositories.

| config | cors (n=4) | flask (n=11) | itsdangerous (n=9) | reporeader (n=27) |
|---|---|---|---|---|
| `legacy_vector` | 0.583 / 0.500 | 0.596 / 0.591 | 0.870 / 0.722 | 0.853 / 0.843 |
| `legacy_vector_rerank` | 0.583 / 1.000 | 0.718 / 0.682 | 0.806 / 0.944 | 0.944 / 0.935 |
| `ast_vector` | 0.750 / 0.750 | 0.776 / 0.864 | 0.917 / 0.889 | 0.941 / 0.861 |
| `ast_vector_rerank` | 0.750 / 1.000 | 0.814 / 0.773 | 1.000 / 1.000 | 0.963 / 0.917 |
| `lexical_only` | 0.875 / 1.000 | 0.848 / 0.955 | 0.944 / 0.944 | 0.914 / 0.917 |
| `hybrid` | 0.875 / 1.000 | 0.803 / 0.818 | 0.870 / 0.944 | 0.910 / 0.880 |
| `hybrid_local_rerank` | 0.750 / 1.000 | 0.833 / 0.864 | 1.000 / 1.000 | 0.963 / 0.898 |
| `ast_vector_nvembed` | 1.000 / 1.000 | 0.826 / 0.909 | 0.944 / 1.000 | 0.944 / 0.861 |
| `hybrid_nvembed` | 0.875 / 1.000 | 0.875 / 0.864 | 0.889 / 1.000 | 0.892 / 0.880 |
| `hybrid_nvidia_rerank` | 1.000 / 1.000 | 0.803 / 0.818 | 0.944 / 0.944 | 0.957 / 0.917 |
| `hybrid_nvembed_nvidia_rerank` | 1.000 / 1.000 | 0.830 / 0.909 | 0.944 / 1.000 | 0.929 / 0.880 |

## Recall@5 / context recall by category

| category | n | `legacy_vector` | `legacy_vector_rerank` | `ast_vector` | `ast_vector_rerank` | `lexical_only` | `hybrid` | `hybrid_local_rerank` | `ast_vector_nvembed` | `hybrid_nvembed` | `hybrid_nvidia_rerank` | `hybrid_nvembed_nvidia_rerank` |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| api_flow | 3 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 0.833 | 1.000 / 0.833 | 1.000 / 1.000 | 1.000 / 0.833 |
| architecture | 2 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 0.750 / 0.750 | 1.000 / 1.000 | 1.000 / 0.750 | 0.500 / 0.250 | 0.500 / 0.500 | 1.000 / 1.000 | 0.500 / 0.500 |
| call_flow | 2 | 0.750 / 0.125 | 0.625 / 0.625 | 0.750 / 0.625 | 0.625 / 0.625 | 0.625 / 0.625 | 0.625 / 0.625 | 0.625 / 0.625 | 0.750 / 0.625 | 0.625 / 0.625 | 0.625 / 0.625 | 0.625 / 0.625 |
| confusable | 6 | 0.833 / 0.667 | 0.833 / 0.833 | 0.833 / 0.667 | 1.000 / 0.833 | 1.000 / 1.000 | 1.000 / 0.833 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 0.833 | 1.000 / 1.000 |
| db_model | 3 | 1.000 / 0.833 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 0.833 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 0.833 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| multi_file | 7 | 0.857 / 0.571 | 0.857 / 0.571 | 1.000 / 0.786 | 1.000 / 0.786 | 0.857 / 0.714 | 0.929 / 0.714 | 1.000 / 0.786 | 1.000 / 0.857 | 1.000 / 0.786 | 0.929 / 0.714 | 1.000 / 0.857 |
| single_file | 17 | 0.941 / 0.765 | 1.000 / 1.000 | 1.000 / 0.824 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 0.941 | 1.000 / 1.000 | 1.000 / 0.941 | 0.941 / 0.941 | 1.000 / 1.000 | 0.941 / 0.941 |
| symbol_lookup | 11 | 1.000 / 0.818 | 1.000 / 0.909 | 1.000 / 1.000 | 1.000 / 0.909 | 1.000 / 1.000 | 1.000 / 0.909 | 0.909 / 0.909 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 0.909 | 1.000 / 1.000 |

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

### `ast_vector` — 9 incomplete-context questions

- **rr-auth-01** (multi_file) _Where is user authentication implemented?_ — missing: `backend/models/User.js`; context: `backend/server.js`, `frontend/src/App.jsx`
- **rr-ret-01** (multi_file) _How are retrieved chunks reranked before they are sent to the LLM?_ — missing: `engine/reranker.py`; context: `engine/main.py`, `engine/vector_db.py`, `DEMO.md`, `engine/chunker.py`
- **rr-ops-01** (confusable) _What does the backend /health endpoint report?_ — missing: `backend/server.js`; context: `engine/main.py`, `engine/vector_db.py`, `scripts/health.js`, `DEMO.md`
- **rr-fe-02** (single_file) _How does the frontend poll for repository indexing status?_ — missing: `frontend/src/App.jsx`; context: `engine/main.py`, `backend/server.js`, `backend/models/Repository.js`
- **rr-arch-03** (call_flow) _What happens after run_indexing_pipeline is called?_ — missing: `engine/chunker.py`, `engine/downloader.py`, `engine/vector_db.py`; context: `engine/main.py`, `DEMO.md`
- **itsd-08** (single_file) _Where are the tests for timestamp signature expiry?_ — missing: `tests/test_itsdangerous/test_timed.py`; context: `docs/timed.rst`, `src/itsdangerous/timed.py`, `src/itsdangerous/exc.py`
- **cors-02** (single_file) _What happens on a preflight OPTIONS request, and what does the preflightContinue option do?_ — missing: `lib/index.js`; context: `test/test.js`
- **flask-02** (confusable) _Where is add_url_rule implemented for the application object itself?_ — missing: `src/flask/sansio/app.py`; context: `src/flask/sansio/scaffold.py`, `src/flask/sansio/blueprints.py`
- **flask-06** (multi_file) _How does jsonify build a JSON response?_ — missing: `src/flask/json/__init__.py`; context: `tests/test_json.py`, `docs/quickstart.rst`, `src/flask/json/provider.py`

### `ast_vector_rerank` — 7 incomplete-context questions

- **rr-auth-01** (multi_file) _Where is user authentication implemented?_ — missing: `backend/models/User.js`; context: `backend/server.js`, `frontend/src/App.jsx`, `DEMO.md`
- **rr-db-02** (db_model) _Where is the ChatSession model used?_ — missing: `backend/server.js`; context: `backend/models/ChatSession.js`, `backend/check_db.js`
- **rr-ret-01** (multi_file) _How are retrieved chunks reranked before they are sent to the LLM?_ — missing: `engine/reranker.py`; context: `engine/main.py`, `DEMO.md`
- **rr-arch-03** (call_flow) _What happens after run_indexing_pipeline is called?_ — missing: `engine/chunker.py`, `engine/downloader.py`, `engine/vector_db.py`; context: `engine/main.py`
- **flask-02** (confusable) _Where is add_url_rule implemented for the application object itself?_ — missing: `src/flask/sansio/app.py`; context: `src/flask/sansio/scaffold.py`, `src/flask/sansio/blueprints.py`, `docs/api.rst`
- **flask-05** (multi_file) _How are blueprints registered on an application, and how is the url_prefix applied?_ — missing: `src/flask/sansio/app.py`; context: `src/flask/sansio/blueprints.py`, `docs/blueprints.rst`
- **flask-07** (symbol_lookup) _Where is the flask run CLI command implemented?_ — missing: `src/flask/cli.py`; context: `docs/cli.rst`, `docs/server.rst`

### `lexical_only` — 6 incomplete-context questions

- **rr-auth-01** (multi_file) _Where is user authentication implemented?_ — missing: `backend/models/User.js`; context: `backend/server.js`, `frontend/src/App.jsx`, `engine/downloader.py`
- **rr-ret-01** (multi_file) _How are retrieved chunks reranked before they are sent to the LLM?_ — missing: `engine/reranker.py`; context: `DEMO.md`, `engine/main.py`
- **rr-arch-01** (architecture) _Which files should I inspect to change how source citations are shown to the user?_ — missing: `engine/main.py`; context: `DEMO.md`, `frontend/vercel.json`, `frontend/src/App.jsx`, `backend/server.js`
- **rr-arch-03** (call_flow) _What happens after run_indexing_pipeline is called?_ — missing: `engine/chunker.py`, `engine/downloader.py`, `engine/vector_db.py`; context: `engine/main.py`
- **itsd-04** (multi_file) _What exception is raised when a payload cannot be decoded during loading?_ — missing: `src/itsdangerous/serializer.py`; context: `src/itsdangerous/exc.py`, `docs/serializer.rst`, `tests/test_itsdangerous/test_serializer.py`
- **flask-05** (multi_file) _How are blueprints registered on an application, and how is the url_prefix applied?_ — missing: `src/flask/sansio/app.py`; context: `src/flask/sansio/blueprints.py`, `src/flask/wrappers.py`, `docs/blueprints.rst`

### `hybrid` — 7 incomplete-context questions

- **rr-auth-01** (multi_file) _Where is user authentication implemented?_ — missing: `backend/models/User.js`; context: `backend/server.js`, `frontend/src/App.jsx`
- **rr-ret-01** (multi_file) _How are retrieved chunks reranked before they are sent to the LLM?_ — missing: `engine/main.py`, `engine/reranker.py`; context: `DEMO.md`, `engine/vector_db.py`
- **rr-fe-02** (single_file) _How does the frontend poll for repository indexing status?_ — missing: `frontend/src/App.jsx`; context: `backend/server.js`, `backend/models/Repository.js`, `engine/main.py`
- **rr-arch-03** (call_flow) _What happens after run_indexing_pipeline is called?_ — missing: `engine/chunker.py`, `engine/downloader.py`, `engine/vector_db.py`; context: `engine/main.py`
- **itsd-04** (multi_file) _What exception is raised when a payload cannot be decoded during loading?_ — missing: `src/itsdangerous/serializer.py`; context: `src/itsdangerous/exc.py`, `docs/serializer.rst`, `tests/test_itsdangerous/test_serializer.py`
- **flask-02** (confusable) _Where is add_url_rule implemented for the application object itself?_ — missing: `src/flask/sansio/app.py`; context: `src/flask/sansio/scaffold.py`, `src/flask/sansio/blueprints.py`
- **flask-07** (symbol_lookup) _Where is the flask run CLI command implemented?_ — missing: `src/flask/cli.py`; context: `docs/cli.rst`

### `hybrid_local_rerank` — 7 incomplete-context questions

- **rr-auth-01** (multi_file) _Where is user authentication implemented?_ — missing: `backend/models/User.js`; context: `backend/server.js`, `frontend/src/App.jsx`
- **rr-db-02** (db_model) _Where is the ChatSession model used?_ — missing: `backend/server.js`; context: `backend/models/ChatSession.js`, `backend/check_db.js`
- **rr-ret-01** (multi_file) _How are retrieved chunks reranked before they are sent to the LLM?_ — missing: `engine/reranker.py`; context: `engine/main.py`, `DEMO.md`
- **rr-arch-01** (architecture) _Which files should I inspect to change how source citations are shown to the user?_ — missing: `engine/main.py`; context: `DEMO.md`, `frontend/src/App.jsx`
- **rr-arch-03** (call_flow) _What happens after run_indexing_pipeline is called?_ — missing: `engine/chunker.py`, `engine/downloader.py`, `engine/vector_db.py`; context: `engine/main.py`
- **flask-05** (multi_file) _How are blueprints registered on an application, and how is the url_prefix applied?_ — missing: `src/flask/sansio/app.py`; context: `src/flask/sansio/blueprints.py`, `docs/blueprints.rst`
- **flask-07** (symbol_lookup) _Where is the flask run CLI command implemented?_ — missing: `src/flask/cli.py`; context: `docs/cli.rst`, `docs/server.rst`

### `ast_vector_nvembed` — 7 incomplete-context questions

- **rr-auth-01** (multi_file) _Where is user authentication implemented?_ — missing: `backend/models/User.js`; context: `frontend/src/App.jsx`, `backend/server.js`
- **rr-api-01** (api_flow) _How does the frontend call the chat query API and read the streamed response?_ — missing: `backend/server.js`; context: `frontend/src/App.jsx`, `engine/main.py`
- **rr-ret-01** (multi_file) _How are retrieved chunks reranked before they are sent to the LLM?_ — missing: `engine/main.py`; context: `engine/reranker.py`, `DEMO.md`
- **rr-arch-01** (architecture) _Which files should I inspect to change how source citations are shown to the user?_ — missing: `engine/main.py`; context: `frontend/src/App.jsx`, `frontend/src/index.css`
- **rr-arch-02** (architecture) _Where are the Docker services for MongoDB and Qdrant defined?_ — missing: `docker-compose.yml`; context: `engine/vector_db.py`, `DEMO.md`, `engine/main.py`
- **rr-arch-03** (call_flow) _What happens after run_indexing_pipeline is called?_ — missing: `engine/chunker.py`, `engine/downloader.py`, `engine/vector_db.py`; context: `engine/main.py`
- **flask-08** (single_file) _How are unhandled exceptions turned into 500 Internal Server Error responses?_ — missing: `src/flask/app.py`; context: `docs/errorhandling.rst`, `docs/reqcontext.rst`

### `hybrid_nvembed` — 7 incomplete-context questions

- **rr-auth-01** (multi_file) _Where is user authentication implemented?_ — missing: `backend/models/User.js`; context: `frontend/src/App.jsx`, `backend/server.js`
- **rr-api-01** (api_flow) _How does the frontend call the chat query API and read the streamed response?_ — missing: `backend/server.js`; context: `frontend/src/App.jsx`, `engine/main.py`
- **rr-ret-01** (multi_file) _How are retrieved chunks reranked before they are sent to the LLM?_ — missing: `engine/reranker.py`; context: `DEMO.md`, `engine/main.py`
- **rr-arch-02** (architecture) _Where are the Docker services for MongoDB and Qdrant defined?_ — missing: `docker-compose.yml`; context: `DEMO.md`, `backend/server.js`, `engine/vector_db.py`
- **rr-arch-03** (call_flow) _What happens after run_indexing_pipeline is called?_ — missing: `engine/chunker.py`, `engine/downloader.py`, `engine/vector_db.py`; context: `engine/main.py`
- **flask-05** (multi_file) _How are blueprints registered on an application, and how is the url_prefix applied?_ — missing: `src/flask/sansio/app.py`; context: `src/flask/sansio/blueprints.py`, `docs/blueprints.rst`
- **flask-08** (single_file) _How are unhandled exceptions turned into 500 Internal Server Error responses?_ — missing: `src/flask/app.py`; context: `docs/errorhandling.rst`, `docs/reqcontext.rst`

### `hybrid_nvidia_rerank` — 6 incomplete-context questions

- **rr-auth-01** (multi_file) _Where is user authentication implemented?_ — missing: `backend/models/User.js`; context: `backend/server.js`, `frontend/src/App.jsx`
- **rr-ret-01** (multi_file) _How are retrieved chunks reranked before they are sent to the LLM?_ — missing: `engine/main.py`, `engine/reranker.py`; context: `DEMO.md`, `engine/vector_db.py`
- **rr-arch-03** (call_flow) _What happens after run_indexing_pipeline is called?_ — missing: `engine/chunker.py`, `engine/downloader.py`, `engine/vector_db.py`; context: `engine/main.py`
- **itsd-04** (multi_file) _What exception is raised when a payload cannot be decoded during loading?_ — missing: `src/itsdangerous/serializer.py`; context: `src/itsdangerous/exc.py`, `docs/serializer.rst`, `tests/test_itsdangerous/test_serializer.py`
- **flask-02** (confusable) _Where is add_url_rule implemented for the application object itself?_ — missing: `src/flask/sansio/app.py`; context: `src/flask/sansio/scaffold.py`, `src/flask/sansio/blueprints.py`
- **flask-07** (symbol_lookup) _Where is the flask run CLI command implemented?_ — missing: `src/flask/cli.py`; context: `docs/cli.rst`

### `hybrid_nvembed_nvidia_rerank` — 6 incomplete-context questions

- **rr-auth-01** (multi_file) _Where is user authentication implemented?_ — missing: `backend/models/User.js`; context: `backend/server.js`, `frontend/src/App.jsx`
- **rr-api-01** (api_flow) _How does the frontend call the chat query API and read the streamed response?_ — missing: `backend/server.js`; context: `frontend/src/App.jsx`, `engine/main.py`
- **rr-ret-01** (multi_file) _How are retrieved chunks reranked before they are sent to the LLM?_ — missing: `engine/reranker.py`; context: `DEMO.md`, `engine/main.py`
- **rr-arch-02** (architecture) _Where are the Docker services for MongoDB and Qdrant defined?_ — missing: `docker-compose.yml`; context: `DEMO.md`, `backend/server.js`, `engine/vector_db.py`
- **rr-arch-03** (call_flow) _What happens after run_indexing_pipeline is called?_ — missing: `engine/chunker.py`, `engine/downloader.py`, `engine/vector_db.py`; context: `engine/main.py`
- **flask-08** (single_file) _How are unhandled exceptions turned into 500 Internal Server Error responses?_ — missing: `src/flask/app.py`; context: `docs/errorhandling.rst`, `docs/reqcontext.rst`

## Per-question delta: `hybrid_nvembed_nvidia_rerank` vs `legacy_vector` (context recall)

- Improved (15): rr-db-02 (+0.50), rr-llm-02 (+1.00), rr-fe-02 (+1.00), rr-conf-01 (+1.00), itsd-02 (+0.50), itsd-04 (+0.50), itsd-05 (+0.50), itsd-08 (+1.00), cors-01 (+1.00), cors-02 (+1.00), flask-02 (+1.00), flask-04 (+1.00), flask-05 (+0.50), flask-06 (+1.00), flask-10 (+1.00)
- Regressed (5): rr-auth-01 (-0.50), rr-api-01 (-0.50), rr-ret-01 (-0.50), rr-arch-02 (-1.00), flask-08 (-1.00)

