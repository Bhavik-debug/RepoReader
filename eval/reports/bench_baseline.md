# Indexing benchmark `baseline` (2026-11-28T12:13:55+00:00)

Embedder: `sentence-transformers/all-MiniLM-L6-v2` · batch size: 64 · Qdrant: `http://localhost:6333` · git: `3714e8b`

| repo | files | chunks | cold s | ms/file | ms/chunk | resync s | resync embedded | edit s | edit embedded | peak RSS MB |
|---|---|---|---|---|---|---|---|---|---|---|
| cors | 10 | 42 | 3.278 | 327.77 | 78.04 | 0.05 | 0 | 1.196 | 16 | 0.0 |
| itsdangerous | 42 | 125 | 8.338 | 198.52 | 66.7 | 0.09 | 0 | 0.506 | 6 | 0.0 |
| reporeader | 28 | 163 | 10.001 | 357.19 | 61.36 | 0.089 | 0 | 0.408 | 8 | 0.0 |
| flask | 213 | 1155 | 71.226 | 334.4 | 61.67 | 0.491 | 0 | 0.997 | 8 | 0.0 |

## Stage breakdown (seconds)

| repo / run | catalog | chunk | diff | discover | embed | finalize | graph | manifest | parse | read | redact | vector_delete | vector_upsert |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| cors cold | 0.017 | 0.001 | 0.0 | 0.003 | 2.779 | 0.025 | 0.002 | 0.001 | 0.016 | 0.001 | 0.009 | 0.0 | 0.041 |
| cors resync | 0.002 |  | 0.0 | 0.002 |  | 0.0 | 0.002 | 0.001 |  | 0.001 | 0.009 | 0.0 | 0.0 |
| cors edit | 0.01 | 0.0 | 0.0 | 0.002 | 1.04 | 0.0 | 0.004 | 0.001 | 0.004 | 0.001 | 0.008 | 0.057 | 0.016 |
| itsdangerous cold | 0.053 | 0.001 | 0.0 | 0.006 | 7.837 | 0.028 | 0.003 | 0.001 | 0.021 | 0.004 | 0.021 | 0.0 | 0.044 |
| itsdangerous resync | 0.004 |  | 0.0 | 0.007 |  | 0.0 | 0.004 | 0.001 |  | 0.004 | 0.021 | 0.0 | 0.0 |
| itsdangerous edit | 0.015 | 0.0 | 0.0 | 0.008 | 0.372 | 0.0 | 0.005 | 0.002 | 0.001 | 0.004 | 0.021 | 0.018 | 0.014 |
| reporeader cold | 0.037 | 0.003 | 0.0 | 0.005 | 9.47 | 0.004 | 0.003 | 0.001 | 0.058 | 0.003 | 0.038 | 0.0 | 0.043 |
| reporeader resync | 0.005 |  | 0.0 | 0.006 |  | 0.0 | 0.003 | 0.001 |  | 0.004 | 0.039 | 0.0 | 0.0 |
| reporeader edit | 0.013 | 0.0 | 0.0 | 0.005 | 0.271 | 0.0 | 0.004 | 0.001 | 0.001 | 0.003 | 0.038 | 0.016 | 0.008 |
| flask cold | 0.338 | 0.012 | 0.001 | 0.038 | 69.61 | 0.007 | 0.065 | 0.004 | 0.156 | 0.022 | 0.259 | 0.0 | 0.391 |
| flask resync | 0.023 |  | 0.001 | 0.06 |  | 0.0 | 0.03 | 0.002 |  | 0.038 | 0.307 | 0.0 | 0.0 |
| flask edit | 0.031 | 0.0 | 0.001 | 0.042 | 0.524 | 0.0 | 0.044 | 0.003 | 0.002 | 0.024 | 0.267 | 0.011 | 0.029 |

## Counters

- **cors cold**: {"chunks_created": 42, "chunks_embedded": 42, "chunks_reused": 0, "embed_requests": 1, "files_ignored": 5, "files_indexed": 10, "files_parsed": 10, "files_seen": 15}; embed batches {"n": 1, "mean_s": 2.779, "max_s": 2.779}
- **cors edit**: {"chunks_created": 16, "chunks_embedded": 16, "chunks_reused": 24, "embed_requests": 1, "files_ignored": 5, "files_indexed": 10, "files_parsed": 4, "files_seen": 15}; embed batches {"n": 1, "mean_s": 1.04, "max_s": 1.04}
- **itsdangerous cold**: {"chunks_created": 125, "chunks_embedded": 125, "chunks_reused": 0, "embed_requests": 2, "files_ignored": 10, "files_indexed": 42, "files_parsed": 42, "files_seen": 52}; embed batches {"n": 2, "mean_s": 3.919, "max_s": 4.211}
- **itsdangerous edit**: {"chunks_created": 6, "chunks_embedded": 6, "chunks_reused": 117, "embed_requests": 1, "files_ignored": 10, "files_indexed": 42, "files_parsed": 4, "files_seen": 52}; embed batches {"n": 1, "mean_s": 0.372, "max_s": 0.372}
- **reporeader cold**: {"chunks_created": 163, "chunks_embedded": 163, "chunks_reused": 0, "embed_requests": 3, "files_ignored": 6, "files_indexed": 28, "files_parsed": 28, "files_seen": 34}; embed batches {"n": 3, "mean_s": 3.157, "max_s": 3.855}
- **reporeader edit**: {"chunks_created": 8, "chunks_embedded": 8, "chunks_reused": 155, "embed_requests": 1, "files_ignored": 6, "files_indexed": 28, "files_parsed": 4, "files_seen": 34}; embed batches {"n": 1, "mean_s": 0.271, "max_s": 0.271}
- **flask cold**: {"chunks_created": 1155, "chunks_embedded": 1155, "chunks_reused": 0, "embed_requests": 19, "files_ignored": 28, "files_indexed": 213, "files_parsed": 213, "files_seen": 241}; embed batches {"n": 19, "mean_s": 3.664, "max_s": 4.112}
- **flask edit**: {"chunks_created": 8, "chunks_embedded": 8, "chunks_reused": 1147, "embed_requests": 1, "files_ignored": 28, "files_indexed": 213, "files_parsed": 4, "files_seen": 241}; embed batches {"n": 1, "mean_s": 0.524, "max_s": 0.524}

## Integrity after the edit sync

- cors: {"qdrant_points": 40, "catalog_chunks": 40, "chunks_without_vector": 0, "stale_paths": []}; download 1.048 s, extract 0.013 s
- itsdangerous: {"qdrant_points": 123, "catalog_chunks": 123, "chunks_without_vector": 0, "stale_paths": []}; download 0.968 s, extract 0.048 s
- reporeader: {"qdrant_points": 163, "catalog_chunks": 163, "chunks_without_vector": 0, "stale_paths": []}
- flask: {"qdrant_points": 1155, "catalog_chunks": 1155, "chunks_without_vector": 0, "stale_paths": []}; download 1.362 s, extract 0.219 s
