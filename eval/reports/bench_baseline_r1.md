# Indexing benchmark `baseline_r1` (2026-11-28T12:51:12+00:00)

Embedder: `sentence-transformers/all-MiniLM-L6-v2` · batch size: 64 · Qdrant: `http://localhost:6333` · git: `3714e8b`

| repo | files | chunks | cold s | ms/file | ms/chunk | resync s | resync embedded | edit s | edit embedded | full re-index s | full re-index embedded |
|---|---|---|---|---|---|---|---|---|---|---|---|
| cors | 10 | 42 | 4.02 | 402.02 | 95.72 | 0.068 | 0 | 1.209 | 16 | 2.669 | 40 |
| itsdangerous | 42 | 125 | 8.42 | 200.49 | 67.36 | 0.13 | 0 | 0.646 | 6 | 8.753 | 123 |
| reporeader | 28 | 163 | 12.38 | 442.16 | 75.95 | 0.122 | 0 | 0.524 | 8 | 11.734 | 163 |
| flask | 213 | 1155 | 81.684 | 383.49 | 70.72 | 0.708 | 0 | 1.289 | 8 | 82.615 | 1155 |

Peak process RSS after all runs: 1707.8 MB (process-wide peak, includes the embedding model).

## Stage breakdown (seconds)

| repo / run | chunk | discover | embed | parse | redact | vector_upsert |
|---|---|---|---|---|---|---|
| cors cold | 0.001 | 0.004 | 3.429 | 0.019 | 0.011 | 0.039 |
| cors resync |  | 0.012 |  |  | 0.014 | 0.0 |
| cors edit | 0.0 | 0.006 | 1.078 | 0.007 | 0.016 | 0.015 |
| itsdangerous cold | 0.003 | 0.023 | 7.772 | 0.036 | 0.038 | 0.068 |
| itsdangerous resync |  | 0.026 |  |  | 0.04 | 0.0 |
| itsdangerous edit | 0.0 | 0.069 | 0.443 | 0.002 | 0.041 | 0.013 |
| reporeader cold | 0.004 | 0.017 | 11.588 | 0.061 | 0.062 | 0.14 |
| reporeader resync |  | 0.023 |  |  | 0.07 | 0.0 |
| reporeader edit | 0.0 | 0.019 | 0.308 | 0.002 | 0.069 | 0.017 |
| flask cold | 0.025 | 0.105 | 79.524 | 0.333 | 0.405 | 0.411 |
| flask resync |  | 0.126 |  |  | 0.413 | 0.0 |
| flask edit | 0.0 | 0.143 | 0.522 | 0.003 | 0.458 | 0.013 |

## Counters

- **cors cold**: {"chunks_embedded": 42, "embed_requests": 1}; embed batches {"n": 1, "mean_s": 3.429, "max_s": 3.429}
- **cors edit**: {"chunks_embedded": 16, "embed_requests": 1}; embed batches {"n": 1, "mean_s": 1.078, "max_s": 1.078}
- **itsdangerous cold**: {"chunks_embedded": 125, "embed_requests": 2}; embed batches {"n": 2, "mean_s": 3.886, "max_s": 3.921}
- **itsdangerous edit**: {"chunks_embedded": 6, "embed_requests": 1}; embed batches {"n": 1, "mean_s": 0.443, "max_s": 0.443}
- **reporeader cold**: {"chunks_embedded": 163, "embed_requests": 3}; embed batches {"n": 3, "mean_s": 3.863, "max_s": 4.382}
- **reporeader edit**: {"chunks_embedded": 8, "embed_requests": 1}; embed batches {"n": 1, "mean_s": 0.308, "max_s": 0.308}
- **flask cold**: {"chunks_embedded": 1155, "embed_requests": 19}; embed batches {"n": 19, "mean_s": 4.185, "max_s": 4.8}
- **flask edit**: {"chunks_embedded": 8, "embed_requests": 1}; embed batches {"n": 1, "mean_s": 0.522, "max_s": 0.522}

## Integrity after the edit sync

- cors: {"qdrant_points": 40, "catalog_chunks": 40, "chunks_without_vector": 0, "stale_paths": []}
- itsdangerous: {"qdrant_points": 123, "catalog_chunks": 123, "chunks_without_vector": 0, "stale_paths": []}
- reporeader: {"qdrant_points": 163, "catalog_chunks": 163, "chunks_without_vector": 0, "stale_paths": []}
- flask: {"qdrant_points": 1155, "catalog_chunks": 1155, "chunks_without_vector": 0, "stale_paths": []}
