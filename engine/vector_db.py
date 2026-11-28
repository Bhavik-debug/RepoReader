"""Qdrant vector store.

- One collection per (repository, embedding-model version): `rr_<repo_id>__<embedding_version>`. Vectors from
  different embedding models can therefore never be mixed; switching models re-indexes into a new collection
  and drops the old one only after the new one is complete.
- Point ids are deterministic (uuid5 of repo/path/lines/content hash), so retries never create duplicates.
- Every search is ALSO filtered by `repo_id` in the payload (defence in depth against cross-repo leakage).
"""
from __future__ import annotations

import logging

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    FilterSelector,
    HasIdCondition,
    MatchAny,
    MatchValue,
    PayloadSchemaType,
    PointStruct,
    VectorParams,
)

logger = logging.getLogger("RepoReader.qdrant")


def collection_name(repo_id: str, embedding_version: str) -> str:
    raw = f"rr_{repo_id}__{embedding_version}"
    return "".join(c if c.isalnum() or c in "_-" else "_" for c in raw)[:250]


class QdrantManager:
    def __init__(self, host: str | None = ":memory:", api_key: str | None = None, client: QdrantClient | None = None):
        self.host = host or ":memory:"
        if client is not None:
            self.client = client
        elif self.host == ":memory:":
            logger.info("Qdrant: in-memory mode (index is lost on restart)")
            self.client = QdrantClient(":memory:")
        else:
            self.client = QdrantClient(url=self.host, api_key=api_key or None, timeout=30)

    def health(self) -> tuple[bool, str]:
        try:
            n = len(self.client.get_collections().collections)
            return True, f"connected ({n} collections)"
        except Exception as exc:  # noqa: BLE001
            return False, f"unreachable ({type(exc).__name__})"

    def exists(self, name: str) -> bool:
        try:
            return bool(self.client.collection_exists(name))
        except Exception:  # noqa: BLE001
            try:
                self.client.get_collection(name)
                return True
            except Exception:  # noqa: BLE001
                return False

    def ensure_collection(self, name: str, dim: int) -> None:
        if self.exists(name):
            info = self.client.get_collection(name)
            size = info.config.params.vectors.size  # type: ignore[union-attr]
            if size != dim:
                raise ValueError(f"Collection {name} has dim {size}, expected {dim}")
            return
        self.client.create_collection(name, vectors_config=VectorParams(size=dim, distance=Distance.COSINE))
        for field in ("repo_id", "file_path"):
            try:
                self.client.create_payload_index(name, field_name=field, field_schema=PayloadSchemaType.KEYWORD)
            except Exception as exc:  # noqa: BLE001 - not supported by in-memory mode in some versions
                logger.debug("payload index on %s not created: %s", field, exc)

    def drop(self, name: str) -> None:
        if self.exists(name):
            self.client.delete_collection(name)

    def drop_repo_collections(self, repo_id: str, keep: str | None = None) -> list[str]:
        prefix = collection_name(repo_id, "")
        dropped = []
        for c in self.client.get_collections().collections:
            if c.name.startswith(prefix) and c.name != keep:
                self.client.delete_collection(c.name)
                dropped.append(c.name)
        return dropped

    def upsert(self, name: str, payloads: list[dict], vectors: list[list[float]]) -> None:
        if not payloads:
            return
        points = [PointStruct(id=p["chunk_id"], vector=v, payload=p) for p, v in zip(payloads, vectors, strict=True)]
        for i in range(0, len(points), 256):
            self.client.upsert(name, points=points[i:i + 256], wait=True)

    def delete_files(self, name: str, repo_id: str, file_paths: list[str]) -> None:
        if not file_paths or not self.exists(name):
            return
        for i in range(0, len(file_paths), 200):
            flt = Filter(must=[FieldCondition(key="repo_id", match=MatchValue(value=repo_id)),
                               FieldCondition(key="file_path", match=MatchAny(any=file_paths[i:i + 200]))])
            self.client.delete(name, points_selector=FilterSelector(filter=flt), wait=True)

    def get_vectors(self, name: str, ids: list[str]) -> dict[str, list[float]]:
        """Existing vectors by point id (used to reuse embeddings for chunks whose text did not change)."""
        out: dict[str, list[float]] = {}
        if not ids or not self.exists(name):
            return out
        for i in range(0, len(ids), 256):
            for p in self.client.retrieve(name, ids=ids[i:i + 256], with_vectors=True, with_payload=False):
                if p.vector is not None:
                    out[str(p.id)] = list(p.vector)  # type: ignore[arg-type]
        return out

    def delete_stale(self, name: str, repo_id: str, keep_ids: list[str], file_paths: list[str] | None) -> None:
        """Delete this repo's points that are NOT in `keep_ids`, restricted to `file_paths` (None = all files).

        Runs after the new points are written (upsert-then-delete), so the previous index stays queryable during
        a sync, and it also removes orphans left by an interrupted earlier run (they are not in keep_ids)."""
        if not self.exists(name) or file_paths == []:
            return
        must = [FieldCondition(key="repo_id", match=MatchValue(value=repo_id))]
        must_not = [HasIdCondition(has_id=keep_ids)] if keep_ids else []
        paths = [None] if file_paths is None else [file_paths[i:i + 200] for i in range(0, len(file_paths), 200)]
        for group in paths:
            conds = must + ([FieldCondition(key="file_path", match=MatchAny(any=group))] if group else [])
            self.client.delete(name, points_selector=FilterSelector(filter=Filter(must=conds, must_not=must_not)), wait=True)

    def search(self, name: str, repo_id: str, vector: list[float], limit: int) -> list[dict]:
        flt = Filter(must=[FieldCondition(key="repo_id", match=MatchValue(value=repo_id))])
        hits = self.client.search(name, query_vector=vector, query_filter=flt, limit=limit, with_payload=True)
        out = []
        for h in hits:
            p = dict(h.payload or {})
            if p.get("repo_id") != repo_id:  # should be impossible given the filter; never trust it blindly
                continue
            p["vector_score"] = float(h.score)
            out.append(p)
        return out

    def count(self, name: str) -> int:
        if not self.exists(name):
            return 0
        return self.client.count(name, exact=True).count
