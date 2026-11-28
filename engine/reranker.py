import os
import logging

logger = logging.getLogger(__name__)


class Reranker:
    """
    Second-stage retrieval: re-scores the top-N vector-search candidates with a local
    cross-encoder (query and chunk are read together), which is far more precise than
    the bi-encoder cosine score alone. Free, runs on CPU, ~90 MB download on first use.
    Set RERANK_MODEL="" to disable and fall back to pure vector ranking.
    """

    _model = None
    _disabled = False

    @classmethod
    def _initialize(cls):
        if cls._model is not None or cls._disabled:
            return
        model_id = os.getenv("RERANK_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2")
        if not model_id:
            cls._disabled = True
            logger.info("Reranking disabled (RERANK_MODEL is empty).")
            return
        try:
            from sentence_transformers import CrossEncoder
            logger.info(f"Loading local cross-encoder reranker '{model_id}'...")
            try:
                cls._model = CrossEncoder(model_id, max_length=512, local_files_only=True)  # cached copy, no network
            except Exception:
                logger.info(f"'{model_id}' not in the local cache yet, downloading from Hugging Face...")
                cls._model = CrossEncoder(model_id, max_length=512)
        except Exception as e:
            cls._disabled = True
            logger.error(f"Failed to load reranker '{model_id}', falling back to vector order: {e}")

    @classmethod
    def is_loaded(cls) -> bool:
        return cls._model is not None

    @classmethod
    def rerank(cls, question: str, candidates: list, top_k: int) -> list:
        """
        candidates: list of match dicts from QdrantManager.search_similar_chunks.
        Returns the top_k matches ordered by cross-encoder relevance (with 'rerank_score' added).
        """
        if not candidates:
            return []
        cls._initialize()
        if cls._model is None:
            return candidates[:top_k]
        try:
            pairs = [(question, f"File: {c['file_path']}\n{c['raw_code_content']}") for c in candidates]
            scores = cls._model.predict(pairs)
            for c, s in zip(candidates, scores):
                c["rerank_score"] = float(s)
            ranked = sorted(candidates, key=lambda c: c["rerank_score"], reverse=True)
            return ranked[:top_k]
        except Exception as e:
            logger.error(f"Reranking failed, falling back to vector order: {e}")
            return candidates[:top_k]
