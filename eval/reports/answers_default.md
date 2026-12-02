# RepoReader RAG evaluation — 2026-11-28T13:16:46+00:00

Dataset: `eval\dataset\questions.json` · answers generated: **True** · judge: **nvidia/nemotron-3-ultra-550b-a55b**

File-level relevance: a chunk ranking is collapsed to the ordered list of unique files. `ctx recall` = share of expected files present in the chunks actually placed in the LLM prompt. `symbol cov` = share of expected identifiers present in that context.

## Retrieval summary (answerable questions)

| config | R@1 | R@3 | R@5 | P@3 | MRR | nDCG@5 | ctx recall | symbol cov | ctx chars | retrieve s/q | degraded q |
|---|---|---|---|---|---|---|---|---|---|---|---|
| `hybrid_local_rerank_t256 @nemotron-3.5-super-vl-120b-a12b` | 0.740 | 0.975 | 0.985 | 0.497 | 0.928 | 0.917 | 0.917 | 0.895 | 4658 | 2.064 | 0 |

## MRR / context recall by repository

`reporeader` and `cors` were inspected while developing; `itsdangerous` and `flask` were not used for any design decision and act as held-out repositories.

| config | cors (n=4) | flask (n=11) | itsdangerous (n=9) | reporeader (n=27) |
|---|---|---|---|---|
| `hybrid_local_rerank_t256 @nemotron-3.5-super-vl-120b-a12b` | 0.750 / 1.000 | 0.848 / 0.864 | 1.000 / 1.000 | 0.963 / 0.898 |

## Recall@5 / context recall by category

| category | n | `hybrid_local_rerank_t256 @nemotron-3.5-super-vl-120b-a12b` |
|---|---|---|
| api_flow | 3 | 1.000 / 1.000 |
| architecture | 2 | 1.000 / 0.750 |
| call_flow | 2 | 0.625 / 0.625 |
| confusable | 6 | 1.000 / 1.000 |
| db_model | 3 | 1.000 / 0.833 |
| multi_file | 7 | 1.000 / 0.786 |
| single_file | 17 | 1.000 / 1.000 |
| symbol_lookup | 11 | 1.000 / 0.909 |

## Answer quality

| config | answers | with citations | citation valid | citation grounded | citation correct file | faithfulness* | unsupported claims* | correct abstention | false abstention |
|---|---|---|---|---|---|---|---|---|---|
| `hybrid_local_rerank_t256 @nemotron-3.5-super-vl-120b-a12b` | 57 | 93.0% | 100.0% | 100.0% | 79.0% | 97.3% | 1.8% | 100.0% | 2.0% |

\* AUTOMATED LLM JUDGE, not human ground truth. Citation columns are computed deterministically against the fixture files (valid = file exists and line range is inside it; grounded = overlaps a chunk that was actually in the prompt; correct file = expected/related file).

## Per-question failure analysis

Questions where the expected files were not all in the LLM context, per config.

### `hybrid_local_rerank_t256 @nemotron-3.5-super-vl-120b-a12b` — 7 incomplete-context questions

- **rr-auth-01** (multi_file) _Where is user authentication implemented?_ — missing: `backend/models/User.js`; context: `backend/server.js`, `frontend/src/App.jsx`
- **rr-db-02** (db_model) _Where is the ChatSession model used?_ — missing: `backend/server.js`; context: `backend/models/ChatSession.js`, `backend/check_db.js`
- **rr-ret-01** (multi_file) _How are retrieved chunks reranked before they are sent to the LLM?_ — missing: `engine/reranker.py`; context: `engine/main.py`, `DEMO.md`
- **rr-arch-01** (architecture) _Which files should I inspect to change how source citations are shown to the user?_ — missing: `engine/main.py`; context: `DEMO.md`, `frontend/src/App.jsx`
- **rr-arch-03** (call_flow) _What happens after run_indexing_pipeline is called?_ — missing: `engine/chunker.py`, `engine/downloader.py`, `engine/vector_db.py`; context: `engine/main.py`
- **flask-05** (multi_file) _How are blueprints registered on an application, and how is the url_prefix applied?_ — missing: `src/flask/sansio/app.py`; context: `src/flask/sansio/blueprints.py`, `docs/blueprints.rst`
- **flask-07** (symbol_lookup) _Where is the flask run CLI command implemented?_ — missing: `src/flask/cli.py`; context: `docs/cli.rst`, `docs/server.rst`

