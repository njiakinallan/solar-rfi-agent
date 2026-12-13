"""Factory that wires together settings, storage, retrieval, LLM and logs."""
from __future__ import annotations

from dataclasses import dataclass

from agent.governance import AuditLog
from agent.llm import OllamaClient
from agent.memory import InteractionStore
from config.settings import Settings, load_settings
from knowledge_base.embeddings import LocalEmbedder, get_embedder
from knowledge_base.ingestion import IngestionService
from knowledge_base.retrieval import Retriever
from knowledge_base.vector_store import VectorStore


@dataclass
class Services:
    settings: Settings
    embedder: LocalEmbedder
    store: VectorStore
    retriever: Retriever
    ingestion: IngestionService
    interactions: InteractionStore
    audit: AuditLog

    def llm(self, model: str | None = None, temperature: float | None = None) -> OllamaClient:
        s = self.settings
        return OllamaClient(s.ollama_host, model or s.ollama_model,
                            s.llm_temperature if temperature is None else temperature,
                            s.llm_num_ctx, s.llm_max_tokens, s.llm_timeout_s)


def build_services(settings: Settings | None = None) -> Services:
    settings = (settings or load_settings()).ensure_directories()
    embedder = get_embedder(settings.embedding_model)
    store = VectorStore(settings.chroma_dir, embedder)
    return Services(
        settings=settings,
        embedder=embedder,
        store=store,
        retriever=Retriever(store, settings),
        ingestion=IngestionService(settings, store),
        interactions=InteractionStore(settings.interactions_dir),
        audit=AuditLog(settings.audit_log_path),
    )
