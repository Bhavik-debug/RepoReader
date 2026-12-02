# Indexing benchmark `optimized512_r2` (2026-11-28T13:00:36+00:00)

Embedder: `sentence-transformers/all-MiniLM-L6-v2` · batch size: 64 · Qdrant: `http://localhost:6333` · git: `3714e8b`

| repo | files | chunks | cold s | ms/file | ms/chunk | resync s | resync embedded | edit s | edit embedded | full re-index s | full re-index embedded |
|---|---|---|---|---|---|---|---|---|---|---|---|
| cors | 10 | 42 | 3.344 | 334.37 | 79.61 | 0.071 | 0 | 0.465 | 5 | 0.135 | 0 |
| itsdangerous | 42 | 125 | 9.107 | 216.82 | 72.85 | 0.061 | 0 | 0.426 | 4 | 0.393 | 0 |
| reporeader | 28 | 163 | 11.115 | 396.98 | 68.19 | 0.087 | 0 | 0.255 | 4 | 0.433 | 0 |
| flask | 213 | 1155 | 77.296 | 362.89 | 66.92 | 0.214 | 0 | 0.654 | 4 | 2.921 | 0 |

Peak process RSS after all runs: 1676.8 MB (process-wide peak, includes the embedding model).

## Stage breakdown (seconds)

| repo / run | catalog | chunk | discover | embed | embed_reuse | finalize | graph | manifest | parse | read | redact | vector_delete | vector_upsert |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| cors cold | 0.025 | 0.001 | 0.029 | 2.823 | 0.0 | 0.013 | 0.005 | 0.002 | 0.022 | 0.002 | 0.012 | 0.053 | 0.039 |
| cors resync | 0.002 |  | 0.002 | 0.0 | 0.0 | 0.0 | 0.004 | 0.003 |  | 0.001 |  | 0.015 | 0.0 |
| cors edit | 0.014 | 0.0 | 0.02 | 0.332 | 0.032 | 0.0 | 0.004 | 0.002 | 0.006 | 0.002 | 0.003 | 0.01 | 0.009 |
| itsdangerous cold | 0.088 | 0.003 | 0.134 | 8.296 | 0.001 | 0.023 | 0.005 | 0.002 | 0.036 | 0.008 | 0.038 | 0.077 | 0.048 |
| itsdangerous resync | 0.003 |  | 0.012 | 0.0 | 0.0 | 0.0 | 0.009 | 0.002 |  | 0.005 |  | 0.018 | 0.0 |
| itsdangerous edit | 0.017 | 0.0 | 0.027 | 0.259 | 0.03 | 0.0 | 0.008 | 0.002 | 0.002 | 0.007 | 0.002 | 0.043 | 0.011 |
| reporeader cold | 0.064 | 0.003 | 0.097 | 10.396 | 0.001 | 0.005 | 0.007 | 0.002 | 0.051 | 0.007 | 0.059 | 0.029 | 0.072 |
| reporeader resync | 0.003 |  | 0.005 | 0.0 | 0.0 | 0.0 | 0.007 | 0.002 |  | 0.003 |  | 0.016 | 0.0 |
| reporeader edit | 0.012 | 0.0 | 0.026 | 0.143 | 0.011 | 0.0 | 0.004 | 0.002 | 0.002 | 0.006 | 0.001 | 0.011 | 0.009 |
| flask cold | 0.459 | 0.025 | 0.671 | 74.415 | 0.007 | 0.005 | 0.054 | 0.004 | 0.25 | 0.042 | 0.429 | 0.051 | 0.498 |
| flask resync | 0.015 |  | 0.07 | 0.0 | 0.0 | 0.0 | 0.042 | 0.001 |  | 0.036 |  | 0.005 | 0.0 |
| flask edit | 0.028 | 0.0 | 0.092 | 0.301 | 0.033 | 0.0 | 0.05 | 0.003 | 0.003 | 0.036 | 0.002 | 0.009 | 0.025 |

## Counters

- **cors cold**: {"chunks_created": 42, "chunks_embedded": 42, "chunks_reused": 0, "chunks_vector_reused": 0, "embed_requests": 1, "files_failed": 0, "files_ignored": 5, "files_indexed": 10, "files_parsed": 10, "files_seen": 15, "points_upserted": 42}; embed batches {"n": 1, "mean_s": 2.823, "max_s": 2.823}
- **cors edit**: {"chunks_created": 16, "chunks_embedded": 5, "chunks_reused": 24, "chunks_vector_reused": 11, "embed_requests": 1, "files_failed": 0, "files_ignored": 5, "files_indexed": 10, "files_parsed": 4, "files_seen": 15, "points_upserted": 10}; embed batches {"n": 1, "mean_s": 0.332, "max_s": 0.332}
- **itsdangerous cold**: {"chunks_created": 125, "chunks_embedded": 125, "chunks_reused": 0, "chunks_vector_reused": 0, "embed_requests": 2, "files_failed": 0, "files_ignored": 10, "files_indexed": 42, "files_parsed": 42, "files_seen": 52, "points_upserted": 125}; embed batches {"n": 2, "mean_s": 4.148, "max_s": 4.189}
- **itsdangerous edit**: {"chunks_created": 6, "chunks_embedded": 4, "chunks_reused": 117, "chunks_vector_reused": 2, "embed_requests": 1, "files_failed": 0, "files_ignored": 10, "files_indexed": 42, "files_parsed": 4, "files_seen": 52, "points_upserted": 6}; embed batches {"n": 1, "mean_s": 0.259, "max_s": 0.259}
- **reporeader cold**: {"chunks_created": 163, "chunks_embedded": 163, "chunks_reused": 0, "chunks_vector_reused": 0, "embed_requests": 3, "files_failed": 0, "files_ignored": 6, "files_indexed": 28, "files_parsed": 28, "files_seen": 34, "points_upserted": 163}; embed batches {"n": 3, "mean_s": 3.465, "max_s": 4.196}
- **reporeader edit**: {"chunks_created": 8, "chunks_embedded": 4, "chunks_reused": 155, "chunks_vector_reused": 4, "embed_requests": 1, "files_failed": 0, "files_ignored": 6, "files_indexed": 28, "files_parsed": 4, "files_seen": 34, "points_upserted": 7}; embed batches {"n": 1, "mean_s": 0.143, "max_s": 0.143}
- **flask cold**: {"chunks_created": 1155, "chunks_embedded": 1155, "chunks_reused": 0, "chunks_vector_reused": 0, "embed_requests": 19, "files_failed": 0, "files_ignored": 28, "files_indexed": 213, "files_parsed": 213, "files_seen": 241, "points_upserted": 1155}; embed batches {"n": 19, "mean_s": 3.917, "max_s": 4.313}
- **flask edit**: {"chunks_created": 8, "chunks_embedded": 4, "chunks_reused": 1147, "chunks_vector_reused": 4, "embed_requests": 1, "files_failed": 0, "files_ignored": 28, "files_indexed": 213, "files_parsed": 4, "files_seen": 241, "points_upserted": 7}; embed batches {"n": 1, "mean_s": 0.301, "max_s": 0.301}

## Integrity after the edit sync

- cors: {"qdrant_points": 40, "catalog_chunks": 40, "chunks_without_vector": 0, "stale_paths": []}
- itsdangerous: {"qdrant_points": 123, "catalog_chunks": 123, "chunks_without_vector": 0, "stale_paths": []}
- reporeader: {"qdrant_points": 163, "catalog_chunks": 163, "chunks_without_vector": 0, "stale_paths": []}
- flask: {"qdrant_points": 1155, "catalog_chunks": 1155, "chunks_without_vector": 0, "stale_paths": []}
