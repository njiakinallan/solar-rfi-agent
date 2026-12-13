"""Persistent local vector storage (ChromaDB) with two collections.

* ``historical_rfis``      - one entry per historical RFI record
* ``installation_manuals`` - one entry per manual chunk (section / page aware)

Embeddings are always computed locally by :class:`LocalEmbedder` and passed to
Chroma explicitly, so Chroma never downloads or calls an embedding service.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import chromadb
from chromadb.config import Settings as ChromaSettings

from knowledge_base.embeddings import LocalEmbedder

COLLECTION_RFIS = "historical_rfis"
COLLECTION_MANUALS = "installation_manuals"
COLLECTIONS = (COLLECTION_RFIS, COLLECTION_MANUALS)


def sanitize_metadata(metadata: dict[str, Any]) -> dict[str, str | int | float | bool]:
    """Chroma only accepts scalar, non-null metadata values."""
    clean: dict[str, str | int | float | bool] = {}
    for key, value in metadata.items():
        if value is None:
            clean[key] = ""
        elif isinstance(value, (bool, int, float, str)):
            clean[key] = value
        elif isinstance(value, (list, tuple, set)):
            clean[key] = "; ".join(str(v) for v in value)
        else:
            clean[key] = str(value)
    return clean


class VectorStore:
    def __init__(self, persist_dir: Path, embedder: LocalEmbedder):
        persist_dir.mkdir(parents=True, exist_ok=True)
        self.embedder = embedder
        self.client = chromadb.PersistentClient(
            path=str(persist_dir),
            settings=ChromaSettings(anonymized_telemetry=False, allow_reset=True),
        )
        self._collections = {
            name: self.client.get_or_create_collection(
                name=name, metadata={"hnsw:space": "cosine"}, embedding_function=None
            )
            for name in COLLECTIONS
        }

    def collection(self, name: str):
        if name not in self._collections:
            raise KeyError(f"Unknown collection {name!r}")
        return self._collections[name]

    # -- writes -----------------------------------------------------------------
    def add(self, name: str, ids: list[str], documents: list[str], metadatas: list[dict],
            embedding_texts: list[str] | None = None, batch_size: int = 128) -> int:
        if not ids:
            return 0
        texts = embedding_texts or documents
        col = self.collection(name)
        for start in range(0, len(ids), batch_size):
            end = start + batch_size
            col.upsert(
                ids=ids[start:end],
                documents=documents[start:end],
                metadatas=[sanitize_metadata(m) for m in metadatas[start:end]],
                embeddings=self.embedder.embed(texts[start:end]),
            )
        return len(ids)

    def update(self, name: str, item_id: str, document: str, metadata: dict, embedding_text: str | None = None):
        self.collection(name).update(
            ids=[item_id],
            documents=[document],
            metadatas=[sanitize_metadata(metadata)],
            embeddings=[self.embedder.embed_query(embedding_text or document)],
        )

    def delete_where(self, name: str, where: dict) -> int:
        col = self.collection(name)
        existing = col.get(where=where, include=[])
        if existing["ids"]:
            col.delete(ids=existing["ids"])
        return len(existing["ids"])

    def reset(self):
        for name in COLLECTIONS:
            self.client.delete_collection(name)
        self._collections = {
            name: self.client.get_or_create_collection(
                name=name, metadata={"hnsw:space": "cosine"}, embedding_function=None
            )
            for name in COLLECTIONS
        }

    # -- reads ------------------------------------------------------------------
    def count(self, name: str) -> int:
        return self.collection(name).count()

    def query(self, name: str, query_embedding: list[float], n_results: int, where: dict | None = None
              ) -> list[dict]:
        col = self.collection(name)
        total = col.count()
        if total == 0:
            return []
        result = col.query(
            query_embeddings=[query_embedding],
            n_results=min(n_results, total),
            where=where or None,
            include=["documents", "metadatas", "distances"],
        )
        rows = []
        for i, item_id in enumerate(result["ids"][0]):
            rows.append({
                "id": item_id,
                "document": result["documents"][0][i],
                "metadata": result["metadatas"][0][i] or {},
                "distance": float(result["distances"][0][i]),
            })
        return rows

    def get(self, name: str, ids: list[str] | None = None, where: dict | None = None,
            limit: int | None = None) -> list[dict]:
        result = self.collection(name).get(
            ids=ids, where=where or None, limit=limit, include=["documents", "metadatas"]
        )
        return [
            {"id": item_id, "document": result["documents"][i], "metadata": result["metadatas"][i] or {}}
            for i, item_id in enumerate(result["ids"])
        ]
