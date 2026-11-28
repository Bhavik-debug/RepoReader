# Indexing benchmark `optimized_default` (2026-11-28T13:02:34+00:00)

Embedder: `sentence-transformers/all-MiniLM-L6-v2` · batch size: 64 · Qdrant: `http://localhost:6333` · git: `3714e8b`

| repo | files | chunks | cold s | ms/file | ms/chunk | resync s | resync embedded | edit s | edit embedded | full re-index s | full re-index embedded |
|---|---|---|---|---|---|---|---|---|---|---|---|
| cors | 10 | 42 | 1.866 | 186.63 | 44.44 | 0.047 | 0 | 0.263 | 5 | 0.172 | 0 |
| itsdangerous | 42 | 125 | 4.299 | 102.36 | 34.39 | 0.099 | 0 | 0.284 | 4 | 0.474 | 0 |
| reporeader | 28 | 163 | 5.532 | 197.58 | 33.94 | 0.08 | 0 | 0.275 | 4 | 0.516 | 0 |
| flask | 213 | 1155 | 36.974 | 173.59 | 32.01 | 0.248 | 0 | 0.365 | 4 | 2.842 | 0 |

Peak process RSS after all runs: 1042.6 MB (process-wide peak, includes the embedding model).

## Stage breakdown (seconds)

| repo / run | catalog | chunk | discover | embed | embed_reuse | finalize | graph | manifest | parse | read | redact | vector_delete | vector_upsert |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| cors cold | 0.027 | 0.001 | 0.032 | 1.339 | 0.0 | 0.006 | 0.005 | 0.003 | 0.021 | 0.002 | 0.015 | 0.043 | 0.032 |
| cors resync | 0.002 |  | 0.004 | 0.0 | 0.0 | 0.0 | 0.004 | 0.002 |  | 0.002 |  | 0.005 | 0.0 |
| cors edit | 0.01 | 0.0 | 0.017 | 0.158 | 0.013 | 0.0 | 0.004 | 0.001 | 0.006 | 0.002 | 0.004 | 0.008 | 0.009 |
| itsdangerous cold | 0.096 | 0.004 | 0.162 | 3.561 | 0.001 | 0.005 | 0.004 | 0.002 | 0.042 | 0.011 | 0.038 | 0.034 | 0.048 |
| itsdangerous resync | 0.003 |  | 0.012 | 0.0 | 0.0 | 0.0 | 0.005 | 0.002 |  | 0.006 |  | 0.015 | 0.0 |
| itsdangerous edit | 0.013 | 0.0 | 0.037 | 0.121 | 0.019 | 0.0 | 0.004 | 0.002 | 0.002 | 0.007 | 0.001 | 0.033 | 0.01 |
| reporeader cold | 0.058 | 0.004 | 0.1 | 4.762 | 0.002 | 0.005 | 0.004 | 0.002 | 0.052 | 0.007 | 0.059 | 0.048 | 0.063 |
| reporeader resync | 0.005 |  | 0.013 | 0.0 | 0.0 | 0.0 | 0.009 | 0.001 |  | 0.007 |  | 0.029 | 0.0 |
| reporeader edit | 0.015 | 0.0 | 0.031 | 0.123 | 0.034 | 0.0 | 0.005 | 0.002 | 0.002 | 0.004 | 0.001 | 0.012 | 0.008 |
| flask cold | 0.429 | 0.023 | 0.8 | 34.187 | 0.011 | 0.004 | 0.065 | 0.003 | 0.256 | 0.048 | 0.459 | 0.04 | 0.337 |
| flask resync | 0.022 |  | 0.062 | 0.0 | 0.0 | 0.0 | 0.049 | 0.002 |  | 0.029 |  | 0.02 | 0.0 |
| flask edit | 0.023 | 0.0 | 0.065 | 0.111 | 0.013 | 0.0 | 0.039 | 0.002 | 0.003 | 0.025 | 0.003 | 0.01 | 0.019 |

## Counters

- **cors cold**: {"chunks_created": 42, "chunks_embedded": 42, "chunks_reused": 0, "chunks_vector_reused": 0, "embed_requests": 1, "files_failed": 0, "files_ignored": 5, "files_indexed": 10, "files_parsed": 10, "files_seen": 15, "points_upserted": 42}; embed batches {"n": 1, "mean_s": 1.339, "max_s": 1.339}
- **cors edit**: {"chunks_created": 16, "chunks_embedded": 5, "chunks_reused": 24, "chunks_vector_reused": 11, "embed_requests": 1, "files_failed": 0, "files_ignored": 5, "files_indexed": 10, "files_parsed": 4, "files_seen": 15, "points_upserted": 10}; embed batches {"n": 1, "mean_s": 0.158, "max_s": 0.158}
- **itsdangerous cold**: {"chunks_created": 125, "chunks_embedded": 125, "chunks_reused": 0, "chunks_vector_reused": 0, "embed_requests": 2, "files_failed": 0, "files_ignored": 10, "files_indexed": 42, "files_parsed": 42, "files_seen": 52, "points_upserted": 125}; embed batches {"n": 2, "mean_s": 1.78, "max_s": 1.79}
- **itsdangerous edit**: {"chunks_created": 6, "chunks_embedded": 4, "chunks_reused": 117, "chunks_vector_reused": 2, "embed_requests": 1, "files_failed": 0, "files_ignored": 10, "files_indexed": 42, "files_parsed": 4, "files_seen": 52, "points_upserted": 6}; embed batches {"n": 1, "mean_s": 0.121, "max_s": 0.121}
- **reporeader cold**: {"chunks_created": 163, "chunks_embedded": 163, "chunks_reused": 0, "chunks_vector_reused": 0, "embed_requests": 3, "files_failed": 0, "files_ignored": 6, "files_indexed": 28, "files_parsed": 28, "files_seen": 34, "points_upserted": 163}; embed batches {"n": 3, "mean_s": 1.587, "max_s": 1.858}
- **reporeader edit**: {"chunks_created": 8, "chunks_embedded": 4, "chunks_reused": 155, "chunks_vector_reused": 4, "embed_requests": 1, "files_failed": 0, "files_ignored": 6, "files_indexed": 28, "files_parsed": 4, "files_seen": 34, "points_upserted": 7}; embed batches {"n": 1, "mean_s": 0.123, "max_s": 0.123}
- **flask cold**: {"chunks_created": 1155, "chunks_embedded": 1155, "chunks_reused": 0, "chunks_vector_reused": 0, "embed_requests": 19, "files_failed": 0, "files_ignored": 28, "files_indexed": 213, "files_parsed": 213, "files_seen": 241, "points_upserted": 1155}; embed batches {"n": 19, "mean_s": 1.799, "max_s": 1.992}
- **flask edit**: {"chunks_created": 8, "chunks_embedded": 4, "chunks_reused": 1147, "chunks_vector_reused": 4, "embed_requests": 1, "files_failed": 0, "files_ignored": 28, "files_indexed": 213, "files_parsed": 4, "files_seen": 241, "points_upserted": 7}; embed batches {"n": 1, "mean_s": 0.111, "max_s": 0.111}

## Integrity after the edit sync

- cors: {"qdrant_points": 40, "catalog_chunks": 40, "chunks_without_vector": 0, "stale_paths": []}
- itsdangerous: {"qdrant_points": 123, "catalog_chunks": 123, "chunks_without_vector": 0, "stale_paths": []}
- reporeader: {"qdrant_points": 163, "catalog_chunks": 163, "chunks_without_vector": 0, "stale_paths": []}
- flask: {"qdrant_points": 1155, "catalog_chunks": 1155, "chunks_without_vector": 0, "stale_paths": []}
