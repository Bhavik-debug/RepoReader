# Indexing performance: measurements and optimizations

All numbers come from `engine/evaluation/bench_index.py` runs saved in `eval/results/bench_*.json` (rendered in
`eval/reports/bench_*.md`). Machine: Windows 11, 12 logical CPUs, CPU-only torch; Qdrant in Docker; local
embedding model `sentence-transformers/all-MiniLM-L6-v2`. Repositories are the pinned evaluation fixtures.

Reproduce:

```bash
cd engine
venv/Scripts/python -m evaluation.bench_index --name optimized_default            # current defaults
venv/Scripts/python -m evaluation.bench_index --name compat512 --max-tokens 512    # pre-optimization vectors
venv/Scripts/python -m evaluation.bench_index --name sweep --repos flask --batch-sizes 16,32,64,128
```

Each repository is measured four ways: **cold** (empty index), **resync** (no changes), **edit** (3 code files
edited by inserting one line, 1 deleted, 1 added), **full re-index** (forced full mode, same embedding model).

## 1. Where the time goes (baseline profile)

Stage instrumentation (`engine/indexing/perf.py`) was added *before* changing anything
(`eval/reports/bench_baseline.md`). Flask (213 files, 1,155 chunks), cold index:

| stage | seconds | share |
|---|---|---|
| **embed** | **69.6** | **97.7%** |
| vector upsert | 0.39 | 0.5% |
| catalog write | 0.34 | 0.5% |
| redact | 0.26 | 0.4% |
| parse | 0.16 | 0.2% |
| everything else (scan, read, chunk, graph, manifest) | < 0.2 | < 0.3% |
| download / extract (measured separately) | 1.4 / 0.2 | |

Conclusions that shaped the work:
- Parallelising parsing or file I/O would save at most ~0.2 s, so it was **not** done.
- The no-change sync already embedded nothing; its remaining cost was re-reading and **re-redacting** every file
  (0.31 s of 0.49 s).
- Editing a file re-embedded **every** chunk of that file, even when only one line changed.
- Embedding microbenchmarks (512 Flask chunks; vectors compared by cosine similarity with the original):

| variant | ms/chunk | vectors vs original |
|---|---|---|
| original (batch 64, unsorted, 512 tokens) | 60.8 | identical |
| sort by length before batching | 56.3 | identical (cos = 1.000000) |
| batch 16 / 32 / 128 (sorted) | 57.9 / 55.3 / 54.3 | identical |
| torch threads 4 / 6 / 8 (default) / 12 | 71.2 / 62.8 / 61.0 / 60.9 | identical |
| dynamic int8 quantisation | 42.5 | **changed** (mean cos 0.92) — rejected |
| **truncate at 256 tokens** (the model card's limit) | **27.5** | **changed** (80% of chunks exceed 256 tokens) |

Batch size and thread count are not levers here (±5%); default batch 64 and torch's 8 threads were kept.

## 2. What was changed

| optimisation | effect | correctness safeguard |
|---|---|---|
| **Raw-content fingerprint** (SHA-256 of the file + `PIPELINE_VERSION`) | unchanged files are not redacted, parsed, chunked, embedded or upserted | content hash, never mtimes; version bump forces reprocessing |
| **Chunk-level vector reuse** (`emb_sha` = hash of the exact embedded text) | an edit re-embeds only chunks whose text changed; a forced full re-index re-embeds nothing | reuse only within the same embedding-model version |
| **Length-sorted batching** in the local embedder | less padding waste | identical vectors (verified) |
| **256-token truncation** as the new local default (`LOCAL_EMBEDDING_MAX_TOKENS=256`) | ~2× faster embedding | retrieval re-evaluated, no regression (section 4); new version string ⇒ new collection, vectors never mixed |
| **Streaming file processing** + staged source writes | memory no longer holds the whole repository; changed files staged on disk | sources become live only at commit |
| **Upsert-then-delete-stale** with "keep these ids" deletion | the previous index stays queryable during a sync; orphans from interrupted runs are removed | deterministic point ids; manifest is the commit point |
| **Bounded parallel NVIDIA embedding requests** (`EMBEDDING_CONCURRENCY`, default 2) | overlaps network latency for hosted embeddings | order preserved; 429 handled per request; content-screening rejections isolated by bisection |
| Atomic progress updates in MongoDB (one `updateOne` per tick, ignored after completion) | no read-modify-write per progress event | late ticks cannot overwrite a finished job |
| Per-file failure isolation | a parser crash on one file falls back to line-window chunks instead of failing the repo | `files_failed` reported |

Not changed, with the reason: batch size (no measurable effect), thread count (default is best), parallel
parsing (< 0.3% of time), int8 quantisation (changes vectors substantially, deprecated API).

## 3. Before / after (interleaved runs on an idle machine)

Baseline = the pre-optimization pipeline at commit `3714e8b` with the same measurement-only instrumentation,
run from a separate git worktree. Runs were interleaved (B, O, B, O) to expose variance.

**Flask (213 files, 1,155 chunks)**

| scenario | baseline r1 / r2 | optimized, 512 tokens r1 / r2 | optimized, **default (256)** |
|---|---|---|---|
| cold index | 81.7 / 75.8 s | 77.4 / 77.3 s | **37.0 s** |
| no-change re-sync | 0.71 / 0.69 s | 0.27 / 0.21 s | **0.25 s** |
| edit sync (3 edited, 1 deleted, 1 added) | 1.29 / 1.25 s (8 chunks embedded) | 0.62 / 0.65 s (4 embedded) | **0.37 s (4 embedded)** |
| forced full re-index, same model | 82.6 / 75.7 s (1,155 embedded) | 2.6 / 2.9 s (0 embedded) | **2.8 s (0 embedded)** |
| peak process memory (whole run) | 1,708 / 1,707 MB | 1,680 / 1,677 MB | **1,043 MB** |

**All repositories, current default vs baseline r1** (cold / no-change re-sync / edit sync)

| repo | files | chunks | baseline | optimized default |
|---|---|---|---|---|
| expressjs/cors | 10 | 42 | 4.0 s / 0.07 s / 1.21 s | 1.9 s / 0.05 s / 0.26 s |
| itsdangerous | 42 | 125 | 8.4 s / 0.13 s / 0.65 s | 4.3 s / 0.10 s / 0.28 s |
| reporeader | 28 | 163 | 12.4 s / 0.12 s / 0.52 s | 5.5 s / 0.08 s / 0.28 s |
| flask | 213 | 1,155 | 81.7 s / 0.71 s / 1.29 s | 37.0 s / 0.25 s / 0.37 s |

Honest reading:
- **Length-sorted batching alone is within run-to-run noise at whole-pipeline level** (cold 75.8–81.7 s baseline
  vs 77.3–77.4 s). It is kept because it is free and vector-identical, but no speed-up is claimed for it.
- The **cold-index** speed-up (≈2.1×) comes from 256-token truncation, a model-configuration change validated by
  retrieval evaluation, not from engineering alone.
- The **sync** speed-ups (≈2.8× no-change, ≈3.4× edit, ≈28× forced full re-index, all vs the baseline mean) come
  from fingerprinting and vector reuse and do not change any vector.
- Integrity after every edit sync: Qdrant points = chunk catalog, no stale paths (`integrity` in the JSON).
- Peak process memory over a whole benchmark run (4 repos, includes torch and the model) fell from ~1.7 GB to
  ~1.0 GB with 256-token truncation (smaller activations); streaming alone saved little at these repo sizes (~30 MB).

## 4. Retrieval quality after optimization

See `eval/reports/retrieval_final.md`. The 256-token setting was first checked on all 57 questions
(`eval/reports/retrieval_perf_check.md`): MRR 0.925 → 0.928, context recall 0.917 → 0.917, and per repository
equal or better including both held-out repositories (Flask MRR 0.833 → 0.848). Differences are within noise:
the claim is *no measurable regression*, not an improvement.

## 5. Indexing UX built on these measurements

The engine reports stage, counts, elapsed time and, once a rate is known, an ETA during embedding. The UI
shows a stage stepper (download → extract → scan & filter → parse & chunk → embed → store), and a percentage
**only** during embedding where the total is known. A previously indexed repository stays fully usable during a
sync (chat, architecture and impact read the previous index until the new one commits).
