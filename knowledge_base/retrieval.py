"""Hybrid retrieval (local vector similarity + keyword overlap) with source references."""
from __future__ import annotations

import re
from dataclasses import dataclass

from config.settings import Settings
from knowledge_base.taxonomy import tokenize
from knowledge_base.vector_store import COLLECTION_MANUALS, COLLECTION_RFIS, VectorStore

VECTOR_WEIGHT = 0.75
KEYWORD_WEIGHT = 0.25


@dataclass
class RetrievedChunk:
    id: str
    collection: str
    text: str
    metadata: dict
    score: float
    vector_score: float = 0.0
    keyword_score: float = 0.0

    @property
    def is_rfi(self) -> bool:
        return self.collection == COLLECTION_RFIS

    def citation(self) -> str:
        """Human-readable reference built only from stored metadata (never generated)."""
        m = self.metadata
        if self.is_rfi:
            parts = [f"RFI {m.get('rfi_number', '?')}"]
            if m.get("subject"):
                parts.append(f"\"{m['subject']}\"")
            if m.get("project_name"):
                parts.append(m["project_name"])
            if m.get("date"):
                parts.append(m["date"])
            return ", ".join(parts) + f" (source: {m.get('source', '?')})"
        parts = [m.get("title") or m.get("source", "?")]
        if m.get("revision"):
            parts.append(f"Rev {m['revision']}")
        if m.get("section_number") or m.get("section_title"):
            parts.append(f"Section {m.get('section_number', '')} {m.get('section_title', '')}".strip())
        if m.get("page") not in (None, ""):
            parts.append(f"p. {m['page']}")
        return ", ".join(parts) + f" (source: {m.get('source', '?')})"

    def to_dict(self) -> dict:
        return {
            "id": self.id, "collection": self.collection, "score": round(self.score, 3),
            "vector_score": round(self.vector_score, 3), "keyword_score": round(self.keyword_score, 3),
            "citation": self.citation(), "metadata": self.metadata, "text": self.text,
        }


def keyword_overlap(query: str, text: str) -> float:
    q = set(tokenize(query))
    if not q:
        return 0.0
    t = set(tokenize(text))
    return len(q & t) / len(q)


def _revision_rank(meta: dict) -> tuple[str, str]:
    return (str(meta.get("document_date", "")), str(meta.get("revision", "")))


def collapse_revisions(results: list[RetrievedChunk]) -> list[RetrievedChunk]:
    """Keep one chunk per (document title, section, chunk text) - the newest revision wins ties.

    Older revisions of the same section are fetched separately for conflict detection, so
    they do not need to occupy top-k slots here.
    """
    best: dict[tuple, RetrievedChunk] = {}
    for r in results:
        m = r.metadata
        body = re.sub(r"[\d\W]+", " ", r.text.lower())[:80]
        key = (m.get("title", ""), m.get("section_number", ""), body)
        current = best.get(key)
        if current is None or r.score > current.score + 0.02 or (
                abs(r.score - current.score) <= 0.02 and _revision_rank(m) > _revision_rank(current.metadata)):
            best[key] = r
    return list(best.values())


class Retriever:
    def __init__(self, store: VectorStore, settings: Settings):
        self.store = store
        self.settings = settings

    def search(self, collection: str, query: str, k: int = 5, where: dict | None = None,
               min_score: float | None = None) -> list[RetrievedChunk]:
        if not query.strip():
            return []
        embedding = self.store.embedder.embed_query(query)
        raw = self.store.query(collection, embedding, n_results=max(k * 4, 20), where=where)
        results = []
        for row in raw:
            vector = max(0.0, 1.0 - row["distance"])
            keyword = keyword_overlap(query, row["document"])
            score = VECTOR_WEIGHT * vector + KEYWORD_WEIGHT * keyword
            results.append(RetrievedChunk(row["id"], collection, row["document"], row["metadata"],
                                          score, vector, keyword))
        if collection == COLLECTION_MANUALS:
            results = collapse_revisions(results)
        results.sort(key=lambda r: r.score, reverse=True)
        threshold = self.settings.min_relevance if min_score is None else min_score
        return [r for r in results if r.score >= threshold][:k]

    def search_rfis(self, query: str, k: int | None = None, where: dict | None = None,
                    min_score: float | None = None) -> list[RetrievedChunk]:
        return self.search(COLLECTION_RFIS, query, k or self.settings.top_k_rfis, where, min_score)

    def search_manuals(self, query: str, k: int | None = None, where: dict | None = None,
                       min_score: float | None = None) -> list[RetrievedChunk]:
        return self.search(COLLECTION_MANUALS, query, k or self.settings.top_k_manuals, where, min_score)

    def get(self, collection: str, item_id: str) -> RetrievedChunk | None:
        rows = self.store.get(collection, ids=[item_id])
        if not rows:
            return None
        row = rows[0]
        return RetrievedChunk(row["id"], collection, row["document"], row["metadata"], 1.0)

    def section_chunks(self, doc_id: str, section_number: str = "", page: int | str | None = None
                       ) -> list[RetrievedChunk]:
        """All chunks of a manual section (or page), in document order."""
        where: dict = {"doc_id": doc_id}
        conditions = [{"doc_id": doc_id}]
        if section_number:
            conditions.append({"section_number": section_number})
        if page not in (None, ""):
            conditions.append({"page": int(page)})
        if len(conditions) > 1:
            where = {"$and": conditions}
        rows = self.store.get(COLLECTION_MANUALS, where=where)
        chunks = [RetrievedChunk(r["id"], COLLECTION_MANUALS, r["document"], r["metadata"], 1.0) for r in rows]
        return sorted(chunks, key=lambda c: int(c.metadata.get("chunk_index", 0)))
