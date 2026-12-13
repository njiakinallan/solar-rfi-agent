"""Local sentence-embedding model (Sentence Transformers, runs on CPU, no API calls).

The model is downloaded once from the public Hugging Face hub (free, no account
needed) and cached locally; afterwards it loads fully offline.
"""
from __future__ import annotations

import logging
import threading
from functools import lru_cache

logger = logging.getLogger(__name__)


class LocalEmbedder:
    def __init__(self, model_name: str, device: str = "cpu"):
        self.model_name = model_name
        self.device = device
        self._model = None
        self._lock = threading.Lock()

    def _load(self):
        if self._model is None:
            with self._lock:
                if self._model is None:
                    from sentence_transformers import SentenceTransformer

                    try:  # prefer the local cache so the app works offline
                        self._model = SentenceTransformer(self.model_name, device=self.device, local_files_only=True)
                    except Exception:
                        logger.info("Embedding model not cached yet; downloading %s once.", self.model_name)
                        self._model = SentenceTransformer(self.model_name, device=self.device)
        return self._model

    @property
    def dimension(self) -> int:
        model = self._load()
        getter = getattr(model, "get_embedding_dimension", None) or model.get_sentence_embedding_dimension
        return int(getter())

    def embed(self, texts: list[str], batch_size: int = 32) -> list[list[float]]:
        if not texts:
            return []
        vectors = self._load().encode(
            [t if t.strip() else " " for t in texts],
            batch_size=batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
            convert_to_numpy=True,
        )
        return vectors.tolist()

    def embed_query(self, text: str) -> list[float]:
        return self.embed([text])[0]


@lru_cache(maxsize=4)
def get_embedder(model_name: str) -> LocalEmbedder:
    return LocalEmbedder(model_name)
