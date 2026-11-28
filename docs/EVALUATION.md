# RAG evaluation: method, results, analysis

All numbers below come from `eval/results/*.json`, produced by `engine/evaluation/run.py`. Nothing is hand-edited.
Reproduce with `npm run eval` (retrieval) and `npm run eval:answers` (answers + judge).

## Correction (added on `feature/ui-redesign-indexing-perf`)

The first version of this report evaluated the NVIDIA reranker **without** the local fallback that production
uses, and did not record per-query failures. Re-checking showed that NVIDIA's hosted reranker returns
HTTP 422 *"input rejected by content safety screening"* for many requests over ordinary source code (e.g. chunks
of `backend/server.js`, `engine/main.py`, `frontend/src/App.jsx`), so **36 of 57** `hybrid_nvidia_rerank` queries
(and the answer evaluation that used that config) ran with no reranker at all. Statements in the first version
that the NVIDIA reranker "ties the local cross-encoder" and is "faster" were wrong. The harness now (a) wraps the
NVIDIA reranker exactly as production does (local cross-encoder fallback per query), (b) records which reranker
scored each query, and (c) reports a `degraded q` count for every config. Corrected results are in
**Results after indexing optimization** at the end of this document.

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
- **Reranker** (`nemotron-3.5-rerank-8b`): **see the correction below.** The numbers in the table above for
  `hybrid_nvidia_rerank` / `hybrid_nvembed_nvidia_rerank` are not a valid measurement of the NVIDIA reranker:
  in 36 / 27 of 57 queries the hosted endpoint rejected the request and that evaluation silently used the fused
  order without any reranker.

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

## Answer results (`eval/results/answers_full.json`)

> Note: the `hybrid_nvidia_rerank` configs in this table ran with 36 of 57 queries un-reranked (see the correction at
> the top). The answer-level conclusions were re-checked on the actual default configuration with no degraded
> queries; see **Answers on the default configuration** at the end.

Three configs, all 57 questions, each answer graded by the automated judge. To separate the effect of the pipeline
from the effect of the model, the new pipeline was run with the *baseline's* model as well as the new primary model.

| config | answers with citations | citation valid | citation grounded | cited file correct | faithfulness\* | unsupported claims\* | abstention\* (6 unanswerable) |
|---|---|---|---|---|---|---|---|
| baseline prompt + `lightning-30b` (as shipped) | 91.2% | 96.0% | 91.5% | 79.5% | 92.5% | 6.6% | 4/6 |
| new pipeline + `lightning-30b` | 77.2% | **100%** | **100%** | 84.8% | 91.1% | 6.8% | 4/6 |
| new pipeline + `super-vl-120b` (default) | 91.2% | **100%** | **100%** | 79.6% | **98.2%** | **0.8%** | **6/6** |

\* automated LLM judge, **not human ground truth**; see the manual check below.

- *valid* = the cited file exists and the line range is inside it. *grounded* = the cited range overlaps a chunk that
  was actually in the prompt. For the baseline, citations are file/line mentions extracted from the prose; bare file
  names are resolved to the unique matching path so the baseline is not penalised for brevity.
- The **pipeline** guarantees citation integrity: 100% valid and grounded by construction, compared with 4% invalid
  and 8.5% ungrounded citations in the baseline's free-text references.
- **Faithfulness did not improve from the pipeline alone.** With the same `lightning-30b` model it is 92.5% vs 91.1%,
  within noise. The large gain (unsupported claims 6.6% → 0.8%) comes with the move to `super-vl-120b`.
- `lightning-30b` often ignores the `[S#]` citation protocol (23% of its answers cite nothing). The validator flags
  these as "uncited" in the UI instead of hiding the problem; `super-vl-120b` follows the protocol.
- Abstention: manual review shows **all three configs refuse all 6 unanswerable questions in substance**. The
  difference is the machine-readable `INSUFFICIENT_CONTEXT` marker (super-vl 6/6, lightning 2/6), which the UI
  uses to show a clear "not enough evidence" notice. The baseline prompt also tells the model to answer off-topic
  questions from general knowledge after a disclaimer, which the new prompt forbids.
- No answer needed the fallback model during this run, and no provider errors occurred.

**Scoring bug found and fixed during this evaluation.** The first scoring pass (a) fell back to prose extraction when
the new pipeline cited nothing and (b) counted bare names like `App.jsx` and code like `res.json()` as invalid file
citations. That under-reported the new pipeline (92.8%/98.7% valid) *and* the baseline (80.5% valid). Both were
fixed in `evaluation/metrics.py`/`run.py`, and the stored answers and judge verdicts were rescored deterministically
with `python -m evaluation.rescore answers_full` (no model calls were repeated).

### How far to trust the judge (`eval/reports/manual_review.md`)

12 sampled claim verdicts were checked by hand against the source. The judge agreed on 9/12, and all 3
disagreements were the judge marking a claim that *is* in the context as unsupported. It is stricter than a human,
so unsupported-claim rates are likely overestimates. On abstention it agreed on 14/18. With 6 unanswerable
questions, abstention numbers are indicative only.

## Summary

| | baseline | upgraded (default config) |
|---|---|---|
| retrieval MRR / R@1 (4-chunk context) | 0.843 / 0.642 | 0.925 / 0.760 |
| context text per answer | 5,694 chars | 4,266 chars |
| citations pointing at real, retrieved lines | 96.0% valid / 91.5% grounded | 100% / 100% (enforced) |
| unsupported claims (automated judge) | 6.6% | 0.8% (mostly from the model upgrade) |

Not improved: call-flow questions (context too small for 4–5 files), prose-over-code ranking with the NVIDIA reranker,
and faithfulness on the same model. Each has a concrete next step listed above.

## Results after indexing optimization (`eval/results/retrieval_final.json`)

Same dataset and 4-chunk budget. `_t256` = local embeddings truncated at 256 tokens (the new default, see
`docs/PERFORMANCE.md`). The NVIDIA config runs exactly as in production: NVIDIA reranker, local cross-encoder
fallback per query.

| config | R@1 | R@3 | MRR | nDCG@5 | ctx recall | degraded q | reranker that scored the queries |
|---|---|---|---|---|---|---|---|
| `legacy_vector_rerank` (baseline) | 0.642 | 0.877 | 0.843 | 0.852 | 0.887 | 0 | local (57) |
| `hybrid_local_rerank` (512 tokens) | 0.740 | 0.956 | 0.925 | 0.908 | 0.917 | 0 | local (57) |
| `hybrid_local_rerank_t256` (**default**) | 0.740 | 0.975 | 0.928 | 0.917 | 0.917 | 0 | local (57) |
| `hybrid_nvidia_rerank_t256` (hosted on) | **0.809** | 0.975 | **0.961** | **0.938** | **0.946** | 0 | NVIDIA 19, local fallback 38 |

Held-out repositories (MRR / context recall): Flask 0.718 / 0.682 (baseline) → 0.848 / 0.864 (default) →
0.864 / 1.000 (NVIDIA + fallback); itsdangerous 0.806 / 0.944 → 1.000 / 1.000 → 1.000 / 1.000.

- The indexing optimizations (fingerprinting, vector reuse, sorted batching) do not change vectors; the 256-token
  default changes them and shows **no regression** (MRR 0.925 → 0.928, identical context recall, equal or better
  on every repository).
- NVIDIA's content screening rejected **38 of 57** reranking requests on these code repositories. On the 19 it
  accepted, it improved ranking enough that the mixed configuration is the best measured one (MRR 0.961, R@1
  0.809). With hosted inference enabled, `RERANK_PROVIDER=nvidia` (with the automatic fallback) is therefore
  recommended; the shipped default remains `local` because hosted inference is off by default.

## Answers on the default configuration (`eval/results/answers_default.json`)

`hybrid_local_rerank_t256` with `nemotron-3.5-super-vl-120b-a12b`, all 57 questions, 0 degraded queries, automated
judge `nemotron-3-ultra-550b-a55b` (not human ground truth; see `eval/reports/manual_review.md` for its accuracy):

| answers with citations | citation valid | citation grounded | cited file correct | faithfulness* | unsupported claims* | abstained on unanswerable* | abstained on answerable* |
|---|---|---|---|---|---|---|---|
| 93.0% | 100% | 100% | 79.0% | 97.3% | 1.8% | 6/6 (marker used 6/6) | 1/51 |

These confirm the earlier conclusions: the backend enforces citation integrity, and with this model ~98%
of claims are judged supported (baseline prompt + `lightning-30b`: 92.5% / 6.6% unsupported).
