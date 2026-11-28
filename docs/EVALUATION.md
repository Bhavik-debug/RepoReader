# RAG evaluation: method, results, analysis

All numbers below come from `eval/results/*.json`, produced by `engine/evaluation/run.py`. Nothing is hand-edited.
Reproduce with `npm run eval` (retrieval) and `npm run eval:answers` (answers + judge).

## Method

**Dataset**: `eval/dataset/questions.json`, 57 questions (51 answerable, 6 unanswerable) over 4 repositories
pinned in `eval/fixtures.json`:

| repo | version | files indexed | role |
|---|---|---|---|
| `reporeader` | this repo at `3a3f020` (pre-upgrade), via `git archive` | 28 | development |
| `expressjs/cors` | 2.8.5 | 10 | development |
| `pallets/itsdangerous` | 2.2.0 | 42 | **held-out** |
| `pallets/flask` | 3.0.3 | 213 | **held-out** |

Categories: single-file, multi-file, symbol lookup, API flow, DB/model, architecture, call flow, confusable
identifiers (e.g. `parseGithubUrl` vs `parse_github_url`, `add_url_rule` defined on 3 classes), and insufficient
evidence. Each question lists `expected_files` (needed for recall), `related_files` (acceptable, counted for
precision) and `expected_symbols`. Labels were written by reading the fixture source at the pinned versions, by
one person. Treat the numbers as directional; with 51 answerable questions, differences of about ±0.02 are noise.

**Held-out discipline**: design decisions (chunking rules, tokenizer, fusion, context budget) were made while
looking only at `reporeader` and `cors`. `itsdangerous` and `flask` were not inspected per question until the final
run, and no parameter was changed afterwards.

**Fairness**: every comparison config puts at most **4 chunks** in the prompt, the same as the baseline, so a gain
cannot come from simply sending more context. Mean context size is reported (`ctx chars`).

**Metrics**: relevance is at file level (a chunk ranking collapses to its ordered unique files) because the
pipelines chunk differently.
- Recall@K / Precision@K / MRR / nDCG@K: over the full ranked candidate list.
- **Context recall**: share of expected files present in the 4 chunks actually sent to the LLM (what matters for answers).
- **Symbol coverage**: share of expected identifiers present in that context.
- Answers: citation validity (file exists and the line range is inside it), groundedness (the cited range overlaps a
  chunk that was in the prompt), correctness (cited file is an expected/related file), **faithfulness and
  unsupported-claim rate from an automated LLM judge** (`nvidia/nemotron-3-ultra-550b-a55b`, a different model
  from the generators; not human ground truth), and correct/false abstention.

**Baseline**: `engine/evaluation/legacy_baseline.py` holds the pre-upgrade filter, 1500/300 window chunker,
embedding text and system prompt verbatim; `legacy_vector_rerank` = MiniLM top-25 → cross-encoder → 4 chunks,
exactly as shipped before the upgrade.

## Retrieval results (`eval/results/retrieval_full.json`)

| config | what it is | R@1 | R@3 | MRR | nDCG@5 | ctx recall | symbol cov | ctx chars | s/query |
|---|---|---|---|---|---|---|---|---|---|
| `legacy_vector` | old chunks, MiniLM only | 0.569 | 0.809 | 0.780 | 0.782 | 0.740 | 0.721 | 5534 | 0.01 |
| **`legacy_vector_rerank`** | **baseline as shipped** | 0.642 | 0.877 | 0.843 | 0.852 | 0.887 | 0.895 | 5694 | 1.64 |
| `ast_vector` | AST chunks, MiniLM only | 0.711 | 0.887 | 0.886 | 0.885 | 0.858 | 0.895 | 3790 | 0.01 |
| `ast_vector_rerank` | AST chunks + local rerank | 0.740 | 0.936 | 0.921 | 0.910 | 0.907 | 0.895 | 4654 | 1.92 |
| `lexical_only` | AST chunks, BM25 + exact | 0.711 | 0.936 | 0.902 | 0.880 | **0.936** | 0.907 | 4196 | 0.01 |
| `hybrid` | vector + BM25 + exact, RRF | 0.681 | 0.946 | 0.877 | 0.885 | 0.887 | 0.907 | 4203 | 0.03 |
| `hybrid_local_rerank` | + local cross-encoder | 0.740 | 0.956 | **0.925** | 0.908 | 0.917 | 0.895 | 4686 | 1.93 |
| `ast_vector_nvembed` | NVIDIA embed-1b only | **0.770** | 0.936 | 0.923 | 0.908 | 0.907 | 0.872 | 4142 | 0.97 |
| `hybrid_nvembed` | hybrid with NVIDIA embed | 0.701 | 0.936 | 0.887 | 0.883 | 0.907 | 0.884 | 4301 | 1.05 |
| **`hybrid_nvidia_rerank`** | **hybrid + NVIDIA rerank-8b (default with hosted on)** | 0.760 | **0.966** | **0.925** | 0.909 | 0.907 | **0.930** | 4266 | 1.19 |
| `hybrid_nvembed_nvidia_rerank` | all NVIDIA | 0.760 | 0.936 | 0.916 | 0.898 | 0.917 | 0.919 | 4396 | 2.18 |

Held-out repositories only (MRR / context recall):

| config | flask (n=11) | itsdangerous (n=9) |
|---|---|---|
| baseline `legacy_vector_rerank` | 0.718 / 0.682 | 0.806 / 0.944 |
| `hybrid_local_rerank` | 0.833 / 0.864 | 1.000 / 1.000 |
| `hybrid_nvidia_rerank` | 0.803 / 0.818 | 0.944 / 0.944 |
| `lexical_only` | 0.848 / 0.955 | 0.944 / 0.944 |

### What improved, and why

1. **Structure-aware chunking is the largest single gain.** Same embedder and reranker, only the chunker changed:
   MRR 0.843 → 0.921 and context recall 0.887 → 0.907, while sending **18% less text** (5694 → 4654 chars). AST
   chunks keep a function whole and put its name, kind and path in the indexed text.
2. **Exact-identifier and lexical retrieval matter for code.** BM25 with identifier splitting
   (`parseGithubUrl` → `parsegithuburl, parse, github, url`) plus an exact symbol/path matcher solved every
   *confusable* question (context recall 0.833 → 1.000 for `hybrid_local_rerank`) and `flask-06`
   (`jsonify` across two files: 0.00 → 1.00).
3. **Reranking is what makes fusion work.** Equal-weight RRF *without* a reranker (`hybrid`) is worse than either
   component alone: MiniLM's weak vector list dilutes BM25. Adding a reranker over the fused top 30 gives the best
   MRR (0.925).
4. Overall, the upgraded pipeline vs the shipped baseline at the same 4-chunk budget: **R@1 0.642 → 0.760, MRR
   0.843 → 0.925, symbol coverage 0.895 → 0.930, 25% less context text**. On the held-out repos MRR rose for both
   (flask 0.718 → 0.803, itsdangerous 0.806 → 0.944).

### NVIDIA models: what the data says

- **Embeddings** (`nemotron-3.5-embed-1b` vs MiniLM): clearly better *as a standalone retriever* (R@1 0.711 →
  0.770, MRR 0.886 → 0.923), but **no gain inside the hybrid + rerank pipeline** (0.925 → 0.916). Hosted
  content screening also rejected 116 of 1,485 chunks (104 in Flask, 10 in RepoReader,
  2 in itsdangerous) with HTTP 422. The ones identified individually were documentation pages (`docs/serializer.rst`, `docs/api.rst`, `docs/appcontext.rst`, …), which look like false positives; the RepoReader ones were not individually identified. Those chunks fell back to lexical-only. Decision: **keep local
  embeddings as the default** (no quota, no data leaving the machine at index time, equal end quality);
  `EMBEDDING_PROVIDER=nvidia` remains available, with versioned collections so switching is safe.
- **Reranker** (`nemotron-3.5-rerank-8b` vs local MS-MARCO MiniLM cross-encoder): tie on MRR (0.925 vs 0.925),
  better R@1 (0.760 vs 0.740), R@3 (0.966 vs 0.956) and symbol coverage (0.930 vs 0.895), slightly lower context
  recall (0.907 vs 0.917), and **faster** on this machine (1.19 s vs 1.93 s per query, since there is no CPU
  inference). It is the default when hosted inference is enabled, with the local cross-encoder as automatic fallback.

### What regressed / failure analysis

- **Prose outranks code (top failure mode).** `rr-ret-01` ("How are retrieved chunks reranked?") lost both expected
  files under the NVIDIA reranker: three of the four slots went to `DEMO.md`, which *explains* reranking in English.
  `flask-07` ("Where is the `flask run` command implemented?") gets four `docs/cli.rst` chunks and never
  `src/flask/cli.py`, with every config. The general-purpose NVIDIA reranker prefers explanatory prose more than the
  MS-MARCO cross-encoder does. Next experiment (not applied, to keep the held-out set clean): cap documentation chunks
  in the context (e.g. ≤ 1) or boost code chunks before reranking, then evaluate on a fresh held-out repo.
- **Call-flow questions did not improve** (context recall 0.625 in every config). "What happens after
  `run_indexing_pipeline` is called?" needs 4–5 files, and a 4-chunk budget cannot hold them. Retrieval should
  follow the call graph the indexer already extracts (`calls` per symbol), i.e. graph expansion of the top hit.
- `flask-02` (`add_url_rule` exists on `App`, `Scaffold` and `Blueprint`): still the hardest confusable case.
  The exact matcher returns all three definitions and the reranker picks between them.
- **Dataset bias**: many questions name identifiers, which favours lexical retrieval (`lexical_only` has the best
  context recall). The set under-represents vague natural-language questions; results should not be read as
  "BM25 is enough".

Per-question detail for every config: `eval/reports/retrieval_full.md`.
