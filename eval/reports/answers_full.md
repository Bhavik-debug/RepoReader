# RepoReader RAG evaluation — 2026-11-28T10:36:46+00:00

Dataset: `eval\dataset\questions.json` · answers generated: **True** · judge: **nvidia/nemotron-3-ultra-550b-a55b**

File-level relevance: a chunk ranking is collapsed to the ordered list of unique files. `ctx recall` = share of expected files present in the chunks actually placed in the LLM prompt. `symbol cov` = share of expected identifiers present in that context.

## Retrieval summary (answerable questions)

| config | R@1 | R@3 | R@5 | P@3 | MRR | nDCG@5 | ctx recall | symbol cov | ctx chars | retrieve s/q |
|---|---|---|---|---|---|---|---|---|---|---|
| `legacy_vector_rerank @nemotron-3.5-lightning-30b-a3b` | 0.642 | 0.877 | 0.946 | 0.451 | 0.843 | 0.852 | 0.887 | 0.895 | 5694 | 1.558 |
| `hybrid_nvidia_rerank @nemotron-3.5-lightning-30b-a3b` | 0.760 | 0.966 | 0.975 | 0.497 | 0.925 | 0.909 | 0.907 | 0.930 | 4266 | 1.271 |
| `hybrid_nvidia_rerank @nemotron-3.5-super-vl-120b-a12b` | 0.760 | 0.966 | 0.975 | 0.497 | 0.925 | 0.909 | 0.907 | 0.930 | 4266 | 1.217 |

## MRR / context recall by repository

`reporeader` and `cors` were inspected while developing; `itsdangerous` and `flask` were not used for any design decision and act as held-out repositories.

| config | cors (n=4) | flask (n=11) | itsdangerous (n=9) | reporeader (n=27) |
|---|---|---|---|---|
| `legacy_vector_rerank @nemotron-3.5-lightning-30b-a3b` | 0.583 / 1.000 | 0.718 / 0.682 | 0.806 / 0.944 | 0.944 / 0.935 |
| `hybrid_nvidia_rerank @nemotron-3.5-lightning-30b-a3b` | 1.000 / 1.000 | 0.803 / 0.818 | 0.944 / 0.944 | 0.957 / 0.917 |
| `hybrid_nvidia_rerank @nemotron-3.5-super-vl-120b-a12b` | 1.000 / 1.000 | 0.803 / 0.818 | 0.944 / 0.944 | 0.957 / 0.917 |

## Recall@5 / context recall by category

| category | n | `legacy_vector_rerank @nemotron-3.5-lightning-30b-a3b` | `hybrid_nvidia_rerank @nemotron-3.5-lightning-30b-a3b` | `hybrid_nvidia_rerank @nemotron-3.5-super-vl-120b-a12b` |
|---|---|---|---|---|
| api_flow | 3 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| architecture | 2 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| call_flow | 2 | 0.625 / 0.625 | 0.625 / 0.625 | 0.625 / 0.625 |
| confusable | 6 | 0.833 / 0.833 | 1.000 / 0.833 | 1.000 / 0.833 |
| db_model | 3 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| multi_file | 7 | 0.857 / 0.571 | 0.929 / 0.714 | 0.929 / 0.714 |
| single_file | 17 | 1.000 / 1.000 | 1.000 / 1.000 | 1.000 / 1.000 |
| symbol_lookup | 11 | 1.000 / 0.909 | 1.000 / 0.909 | 1.000 / 0.909 |

## Answer quality

| config | answers | with citations | citation valid | citation grounded | citation correct file | faithfulness* | unsupported claims* | correct abstention | false abstention |
|---|---|---|---|---|---|---|---|---|---|
| `legacy_vector_rerank @nemotron-3.5-lightning-30b-a3b` | 57 | 91.2% | 96.0% | 91.5% | 79.5% | 92.5% | 6.6% | 66.7% | 0.0% |
| `hybrid_nvidia_rerank @nemotron-3.5-lightning-30b-a3b` | 57 | 77.2% | 100.0% | 100.0% | 84.8% | 91.1% | 6.8% | 66.7% | 0.0% |
| `hybrid_nvidia_rerank @nemotron-3.5-super-vl-120b-a12b` | 57 | 91.2% | 100.0% | 100.0% | 79.6% | 98.2% | 0.8% | 100.0% | 0.0% |

\* AUTOMATED LLM JUDGE, not human ground truth. Citation columns are computed deterministically against the fixture files (valid = file exists and line range is inside it; grounded = overlaps a chunk that was actually in the prompt; correct file = expected/related file).

## Per-question failure analysis

Questions where the expected files were not all in the LLM context, per config.

### `legacy_vector_rerank @nemotron-3.5-lightning-30b-a3b` — 8 incomplete-context questions

- **rr-auth-01** (multi_file) _Where is user authentication implemented?_ — missing: `backend/models/User.js`; context: `backend/server.js`, `frontend/src/App.jsx`, `engine/main.py`
- **rr-ret-01** (multi_file) _How are retrieved chunks reranked before they are sent to the LLM?_ — missing: `engine/reranker.py`; context: `DEMO.md`, `engine/main.py`
- **rr-arch-03** (call_flow) _What happens after run_indexing_pipeline is called?_ — missing: `engine/chunker.py`, `engine/downloader.py`, `engine/vector_db.py`; context: `engine/main.py`, `DEMO.md`
- **itsd-05** (multi_file) _How is key rotation with multiple secret keys supported?_ — missing: `src/itsdangerous/serializer.py`; context: `src/itsdangerous/signer.py`, `docs/concepts.rst`
- **flask-02** (confusable) _Where is add_url_rule implemented for the application object itself?_ — missing: `src/flask/sansio/app.py`; context: `src/flask/sansio/scaffold.py`, `docs/api.rst`
- **flask-05** (multi_file) _How are blueprints registered on an application, and how is the url_prefix applied?_ — missing: `src/flask/sansio/app.py`; context: `src/flask/sansio/blueprints.py`, `docs/blueprints.rst`
- **flask-06** (multi_file) _How does jsonify build a JSON response?_ — missing: `src/flask/json/__init__.py`, `src/flask/json/provider.py`; context: `docs/patterns/javascript.rst`, `docs/testing.rst`, `docs/quickstart.rst`, `src/flask/wrappers.py`
- **flask-07** (symbol_lookup) _Where is the flask run CLI command implemented?_ — missing: `src/flask/cli.py`; context: `docs/cli.rst`, `docs/server.rst`

### `hybrid_nvidia_rerank @nemotron-3.5-lightning-30b-a3b` — 6 incomplete-context questions

- **rr-auth-01** (multi_file) _Where is user authentication implemented?_ — missing: `backend/models/User.js`; context: `backend/server.js`, `frontend/src/App.jsx`
- **rr-ret-01** (multi_file) _How are retrieved chunks reranked before they are sent to the LLM?_ — missing: `engine/main.py`, `engine/reranker.py`; context: `DEMO.md`, `engine/vector_db.py`
- **rr-arch-03** (call_flow) _What happens after run_indexing_pipeline is called?_ — missing: `engine/chunker.py`, `engine/downloader.py`, `engine/vector_db.py`; context: `engine/main.py`
- **itsd-04** (multi_file) _What exception is raised when a payload cannot be decoded during loading?_ — missing: `src/itsdangerous/serializer.py`; context: `src/itsdangerous/exc.py`, `docs/serializer.rst`, `tests/test_itsdangerous/test_serializer.py`
- **flask-02** (confusable) _Where is add_url_rule implemented for the application object itself?_ — missing: `src/flask/sansio/app.py`; context: `src/flask/sansio/scaffold.py`, `src/flask/sansio/blueprints.py`
- **flask-07** (symbol_lookup) _Where is the flask run CLI command implemented?_ — missing: `src/flask/cli.py`; context: `docs/cli.rst`

### `hybrid_nvidia_rerank @nemotron-3.5-super-vl-120b-a12b` — 6 incomplete-context questions

- **rr-auth-01** (multi_file) _Where is user authentication implemented?_ — missing: `backend/models/User.js`; context: `backend/server.js`, `frontend/src/App.jsx`
- **rr-ret-01** (multi_file) _How are retrieved chunks reranked before they are sent to the LLM?_ — missing: `engine/main.py`, `engine/reranker.py`; context: `DEMO.md`, `engine/vector_db.py`
- **rr-arch-03** (call_flow) _What happens after run_indexing_pipeline is called?_ — missing: `engine/chunker.py`, `engine/downloader.py`, `engine/vector_db.py`; context: `engine/main.py`
- **itsd-04** (multi_file) _What exception is raised when a payload cannot be decoded during loading?_ — missing: `src/itsdangerous/serializer.py`; context: `src/itsdangerous/exc.py`, `docs/serializer.rst`, `tests/test_itsdangerous/test_serializer.py`
- **flask-02** (confusable) _Where is add_url_rule implemented for the application object itself?_ — missing: `src/flask/sansio/app.py`; context: `src/flask/sansio/scaffold.py`, `src/flask/sansio/blueprints.py`
- **flask-07** (symbol_lookup) _Where is the flask run CLI command implemented?_ — missing: `src/flask/cli.py`; context: `docs/cli.rst`

## Per-question delta: `hybrid_nvidia_rerank @nemotron-3.5-super-vl-120b-a12b` vs `legacy_vector_rerank @nemotron-3.5-lightning-30b-a3b` (context recall)

- Improved (3): itsd-05 (+0.50), flask-05 (+0.50), flask-06 (+1.00)
- Regressed (2): rr-ret-01 (-0.50), itsd-04 (-0.50)

