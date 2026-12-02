# Indexing benchmark `baseline_r2` (2026-11-28T12:57:06+00:00)

Embedder: `sentence-transformers/all-MiniLM-L6-v2` · batch size: 64 · Qdrant: `http://localhost:6333` · git: `3714e8b`

| repo | files | chunks | cold s | ms/file | ms/chunk | resync s | resync embedded | edit s | edit embedded | full re-index s | full re-index embedded |
|---|---|---|---|---|---|---|---|---|---|---|---|
| cors | 10 | 42 | 3.294 | 329.38 | 78.42 | 0.088 | 0 | 1.138 | 16 | 2.635 | 40 |
| itsdangerous | 42 | 125 | 8.738 | 208.05 | 69.91 | 0.089 | 0 | 0.548 | 6 | 7.894 | 123 |
| reporeader | 28 | 163 | 10.947 | 390.97 | 67.16 | 0.142 | 0 | 0.444 | 8 | 10.639 | 163 |
| flask | 213 | 1155 | 75.781 | 355.78 | 65.61 | 0.689 | 0 | 1.248 | 8 | 75.68 | 1155 |

Peak process RSS after all runs: 1707.4 MB (process-wide peak, includes the embedding model).

## Stage breakdown (seconds)

| repo / run | chunk | discover | embed | parse | redact | vector_upsert |
|---|---|---|---|---|---|---|
| cors cold | 0.001 | 0.005 | 2.822 | 0.024 | 0.015 | 0.043 |
| cors resync |  | 0.009 |  |  | 0.017 | 0.0 |
| cors edit | 0.0 | 0.003 | 1.037 | 0.006 | 0.01 | 0.01 |
| itsdangerous cold | 0.003 | 0.018 | 8.156 | 0.037 | 0.035 | 0.064 |
| itsdangerous resync |  | 0.021 |  |  | 0.034 | 0.0 |
| itsdangerous edit | 0.0 | 0.022 | 0.389 | 0.002 | 0.037 | 0.009 |
| reporeader cold | 0.003 | 0.017 | 10.346 | 0.054 | 0.07 | 0.056 |
| reporeader resync |  | 0.018 |  |  | 0.07 | 0.0 |
| reporeader edit | 0.0 | 0.019 | 0.298 | 0.002 | 0.062 | 0.014 |
| flask cold | 0.018 | 0.108 | 73.582 | 0.219 | 0.374 | 0.448 |
| flask resync |  | 0.124 |  |  | 0.445 | 0.0 |
| flask edit | 0.0 | 0.12 | 0.518 | 0.002 | 0.471 | 0.011 |

## Counters

- **cors cold**: {"chunks_embedded": 42, "embed_requests": 1}; embed batches {"n": 1, "mean_s": 2.822, "max_s": 2.822}
- **cors edit**: {"chunks_embedded": 16, "embed_requests": 1}; embed batches {"n": 1, "mean_s": 1.037, "max_s": 1.037}
- **itsdangerous cold**: {"chunks_embedded": 125, "embed_requests": 2}; embed batches {"n": 2, "mean_s": 4.078, "max_s": 4.218}
- **itsdangerous edit**: {"chunks_embedded": 6, "embed_requests": 1}; embed batches {"n": 1, "mean_s": 0.389, "max_s": 0.389}
- **reporeader cold**: {"chunks_embedded": 163, "embed_requests": 3}; embed batches {"n": 3, "mean_s": 3.449, "max_s": 4.047}
- **reporeader edit**: {"chunks_embedded": 8, "embed_requests": 1}; embed batches {"n": 1, "mean_s": 0.298, "max_s": 0.298}
- **flask cold**: {"chunks_embedded": 1155, "embed_requests": 19}; embed batches {"n": 19, "mean_s": 3.873, "max_s": 4.222}
- **flask edit**: {"chunks_embedded": 8, "embed_requests": 1}; embed batches {"n": 1, "mean_s": 0.518, "max_s": 0.518}

## Integrity after the edit sync

- cors: {"qdrant_points": 40, "catalog_chunks": 40, "chunks_without_vector": 0, "stale_paths": []}
- itsdangerous: {"qdrant_points": 123, "catalog_chunks": 123, "chunks_without_vector": 0, "stale_paths": []}
- reporeader: {"qdrant_points": 163, "catalog_chunks": 163, "chunks_without_vector": 0, "stale_paths": []}
- flask: {"qdrant_points": 1155, "catalog_chunks": 1155, "chunks_without_vector": 0, "stale_paths": []}
