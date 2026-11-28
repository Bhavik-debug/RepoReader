# Indexing benchmark `optimized512_r1` (2026-11-28T12:55:03+00:00)

Embedder: `sentence-transformers/all-MiniLM-L6-v2` · batch size: 64 · Qdrant: `http://localhost:6333` · git: `3714e8b`

| repo | files | chunks | cold s | ms/file | ms/chunk | resync s | resync embedded | edit s | edit embedded | full re-index s | full re-index embedded |
|---|---|---|---|---|---|---|---|---|---|---|---|
| cors | 10 | 42 | 3.779 | 377.88 | 89.97 | 0.065 | 0 | 0.586 | 5 | 0.208 | 0 |
| itsdangerous | 42 | 125 | 9.938 | 236.63 | 79.51 | 0.111 | 0 | 0.509 | 4 | 0.594 | 0 |
| reporeader | 28 | 163 | 12.31 | 439.64 | 75.52 | 0.071 | 0 | 0.299 | 4 | 0.405 | 0 |
| flask | 213 | 1155 | 77.404 | 363.4 | 67.02 | 0.27 | 0 | 0.621 | 4 | 2.617 | 0 |

Peak process RSS after all runs: 1679.9 MB (process-wide peak, includes the embedding model).

## Stage breakdown (seconds)

| repo / run | catalog | chunk | discover | embed | embed_reuse | finalize | graph | manifest | parse | read | redact | vector_delete | vector_upsert |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| cors cold | 0.041 | 0.001 | 0.026 | 3.038 | 0.0 | 0.011 | 0.007 | 0.005 | 0.022 | 0.001 | 0.012 | 0.052 | 0.041 |
| cors resync | 0.006 |  | 0.006 | 0.0 | 0.0 | 0.0 | 0.008 | 0.004 |  | 0.003 |  | 0.01 | 0.0 |
| cors edit | 0.016 | 0.0 | 0.019 | 0.382 | 0.037 | 0.0 | 0.003 | 0.004 | 0.007 | 0.002 | 0.005 | 0.016 | 0.05 |
| itsdangerous cold | 0.139 | 0.004 | 0.176 | 9.094 | 0.002 | 0.01 | 0.005 | 0.004 | 0.034 | 0.01 | 0.039 | 0.036 | 0.038 |
| itsdangerous resync | 0.004 |  | 0.016 | 0.0 | 0.0 | 0.0 | 0.011 | 0.003 |  | 0.009 |  | 0.015 | 0.0 |
| itsdangerous edit | 0.014 | 0.0 | 0.028 | 0.341 | 0.033 | 0.0 | 0.006 | 0.002 | 0.002 | 0.008 | 0.002 | 0.021 | 0.014 |
| reporeader cold | 0.054 | 0.005 | 0.128 | 11.458 | 0.002 | 0.022 | 0.006 | 0.001 | 0.067 | 0.009 | 0.067 | 0.044 | 0.106 |
| reporeader resync | 0.004 |  | 0.005 | 0.0 | 0.0 | 0.0 | 0.005 | 0.002 |  | 0.003 |  | 0.016 | 0.0 |
| reporeader edit | 0.011 | 0.0 | 0.017 | 0.155 | 0.036 | 0.0 | 0.004 | 0.001 | 0.001 | 0.003 | 0.001 | 0.018 | 0.012 |
| flask cold | 0.528 | 0.015 | 0.387 | 75.15 | 0.006 | 0.005 | 0.056 | 0.003 | 0.156 | 0.02 | 0.264 | 0.04 | 0.419 |
| flask resync | 0.013 |  | 0.118 | 0.0 | 0.0 | 0.0 | 0.037 | 0.002 |  | 0.044 |  | 0.004 | 0.0 |
| flask edit | 0.029 | 0.0 | 0.081 | 0.292 | 0.034 | 0.0 | 0.053 | 0.002 | 0.004 | 0.031 | 0.001 | 0.025 | 0.008 |

## Counters

- **cors cold**: {"chunks_created": 42, "chunks_embedded": 42, "chunks_reused": 0, "chunks_vector_reused": 0, "embed_requests": 1, "files_failed": 0, "files_ignored": 5, "files_indexed": 10, "files_parsed": 10, "files_seen": 15, "points_upserted": 42}; embed batches {"n": 1, "mean_s": 3.038, "max_s": 3.038}
- **cors edit**: {"chunks_created": 16, "chunks_embedded": 5, "chunks_reused": 24, "chunks_vector_reused": 11, "embed_requests": 1, "files_failed": 0, "files_ignored": 5, "files_indexed": 10, "files_parsed": 4, "files_seen": 15, "points_upserted": 10}; embed batches {"n": 1, "mean_s": 0.382, "max_s": 0.382}
- **itsdangerous cold**: {"chunks_created": 125, "chunks_embedded": 125, "chunks_reused": 0, "chunks_vector_reused": 0, "embed_requests": 2, "files_failed": 0, "files_ignored": 10, "files_indexed": 42, "files_parsed": 42, "files_seen": 52, "points_upserted": 125}; embed batches {"n": 2, "mean_s": 4.547, "max_s": 4.623}
- **itsdangerous edit**: {"chunks_created": 6, "chunks_embedded": 4, "chunks_reused": 117, "chunks_vector_reused": 2, "embed_requests": 1, "files_failed": 0, "files_ignored": 10, "files_indexed": 42, "files_parsed": 4, "files_seen": 52, "points_upserted": 6}; embed batches {"n": 1, "mean_s": 0.341, "max_s": 0.341}
- **reporeader cold**: {"chunks_created": 163, "chunks_embedded": 163, "chunks_reused": 0, "chunks_vector_reused": 0, "embed_requests": 3, "files_failed": 0, "files_ignored": 6, "files_indexed": 28, "files_parsed": 28, "files_seen": 34, "points_upserted": 163}; embed batches {"n": 3, "mean_s": 3.819, "max_s": 5.163}
- **reporeader edit**: {"chunks_created": 8, "chunks_embedded": 4, "chunks_reused": 155, "chunks_vector_reused": 4, "embed_requests": 1, "files_failed": 0, "files_ignored": 6, "files_indexed": 28, "files_parsed": 4, "files_seen": 34, "points_upserted": 7}; embed batches {"n": 1, "mean_s": 0.155, "max_s": 0.155}
- **flask cold**: {"chunks_created": 1155, "chunks_embedded": 1155, "chunks_reused": 0, "chunks_vector_reused": 0, "embed_requests": 19, "files_failed": 0, "files_ignored": 28, "files_indexed": 213, "files_parsed": 213, "files_seen": 241, "points_upserted": 1155}; embed batches {"n": 19, "mean_s": 3.955, "max_s": 4.43}
- **flask edit**: {"chunks_created": 8, "chunks_embedded": 4, "chunks_reused": 1147, "chunks_vector_reused": 4, "embed_requests": 1, "files_failed": 0, "files_ignored": 28, "files_indexed": 213, "files_parsed": 4, "files_seen": 241, "points_upserted": 7}; embed batches {"n": 1, "mean_s": 0.292, "max_s": 0.292}

## Integrity after the edit sync

- cors: {"qdrant_points": 40, "catalog_chunks": 40, "chunks_without_vector": 0, "stale_paths": []}
- itsdangerous: {"qdrant_points": 123, "catalog_chunks": 123, "chunks_without_vector": 0, "stale_paths": []}
- reporeader: {"qdrant_points": 163, "catalog_chunks": 163, "chunks_without_vector": 0, "stale_paths": []}
- flask: {"qdrant_points": 1155, "catalog_chunks": 1155, "chunks_without_vector": 0, "stale_paths": []}
