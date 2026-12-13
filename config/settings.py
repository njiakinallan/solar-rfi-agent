"""Central configuration for the Solar RFI Agent.

All values can be overridden with environment variables or a local ``.env`` file
(see ``.env.example``). The configuration enforces the project's cost and privacy
rules: the LLM must be served by a *local* Ollama instance and Ollama cloud
models are rejected.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, replace
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parent.parent
load_dotenv(PROJECT_ROOT / ".env", override=False)

# Keep third-party libraries from sending usage telemetry.
os.environ.setdefault("ANONYMIZED_TELEMETRY", "False")
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

LOCAL_HOSTNAMES = {"localhost", "127.0.0.1", "::1", "0.0.0.0"}


class ConfigurationError(ValueError):
    """Raised when a configuration value violates the project rules."""


def is_local_url(url: str) -> bool:
    """Return True when ``url`` points to this computer."""
    host = (urlparse(url).hostname or "").lower()
    return host in LOCAL_HOSTNAMES


def is_cloud_model(model_name: str) -> bool:
    """Ollama cloud models are tagged ``-cloud`` / ``:cloud`` (e.g. ``gpt-oss:120b-cloud``)."""
    name = (model_name or "").lower()
    tag = name.split(":", 1)[1] if ":" in name else ""
    return name.endswith("-cloud") or tag == "cloud" or tag.endswith("-cloud")


def _path(env_name: str, default: Path) -> Path:
    value = os.getenv(env_name)
    path = Path(value) if value else default
    return path if path.is_absolute() else (PROJECT_ROOT / path)


def _float(env_name: str, default: float) -> float:
    try:
        return float(os.getenv(env_name, default))
    except ValueError:
        return default


def _int(env_name: str, default: int) -> int:
    try:
        return int(os.getenv(env_name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    # Local LLM (Ollama)
    ollama_host: str = "http://localhost:11434"
    ollama_model: str = "llama3.2"
    llm_temperature: float = 0.1
    llm_num_ctx: int = 8192
    llm_max_tokens: int = 900
    llm_timeout_s: int = 300

    # Local embeddings (Sentence Transformers)
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"

    # Retrieval
    top_k_rfis: int = 5
    top_k_manuals: int = 5
    min_relevance: float = 0.35
    chunk_size_words: int = 220
    chunk_overlap_words: int = 40

    # Storage
    data_dir: Path = PROJECT_ROOT / "data"
    database_dir: Path = PROJECT_ROOT / "database"
    logs_dir: Path = PROJECT_ROOT / "logs"

    @property
    def historical_rfis_dir(self) -> Path:
        return self.data_dir / "historical_rfis"

    @property
    def manuals_dir(self) -> Path:
        return self.data_dir / "installation_manuals"

    @property
    def processed_dir(self) -> Path:
        return self.data_dir / "processed"

    @property
    def interactions_dir(self) -> Path:
        return self.data_dir / "interactions"

    @property
    def synthetic_dir(self) -> Path:
        return PROJECT_ROOT / "data" / "synthetic_examples"

    @property
    def chroma_dir(self) -> Path:
        return self.database_dir / "chroma"

    @property
    def registry_path(self) -> Path:
        return self.processed_dir / "document_registry.json"

    @property
    def audit_log_path(self) -> Path:
        return self.logs_dir / "audit_log.jsonl"

    def validate(self) -> "Settings":
        if not is_local_url(self.ollama_host):
            raise ConfigurationError(
                f"OLLAMA_HOST={self.ollama_host!r} is not local. This project only allows a "
                "locally running Ollama server (e.g. http://localhost:11434)."
            )
        if is_cloud_model(self.ollama_model):
            raise ConfigurationError(
                f"Model {self.ollama_model!r} is an Ollama cloud model. Only local models are allowed."
            )
        if not 0.0 <= self.llm_temperature <= 1.5:
            raise ConfigurationError("LLM temperature must be between 0 and 1.5")
        if self.chunk_overlap_words >= self.chunk_size_words:
            raise ConfigurationError("Chunk overlap must be smaller than chunk size")
        return self

    def ensure_directories(self) -> "Settings":
        for path in (
            self.historical_rfis_dir,
            self.manuals_dir,
            self.processed_dir,
            self.interactions_dir,
            self.chroma_dir,
            self.logs_dir,
        ):
            path.mkdir(parents=True, exist_ok=True)
        return self

    def with_overrides(self, **changes) -> "Settings":
        return replace(self, **changes).validate()


def load_settings() -> Settings:
    """Build settings from environment variables (and ``.env``)."""
    settings = Settings(
        ollama_host=os.getenv("OLLAMA_HOST_URL", os.getenv("SOLAR_RFI_OLLAMA_HOST", "http://localhost:11434")),
        ollama_model=os.getenv("OLLAMA_MODEL", "llama3.2"),
        llm_temperature=_float("LLM_TEMPERATURE", 0.1),
        llm_num_ctx=_int("LLM_NUM_CTX", 8192),
        llm_max_tokens=_int("LLM_MAX_TOKENS", 900),
        llm_timeout_s=_int("LLM_TIMEOUT_SECONDS", 300),
        embedding_model=os.getenv("EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2"),
        top_k_rfis=_int("TOP_K_RFIS", 5),
        top_k_manuals=_int("TOP_K_MANUALS", 5),
        min_relevance=_float("MIN_RELEVANCE", 0.35),
        chunk_size_words=_int("CHUNK_SIZE_WORDS", 220),
        chunk_overlap_words=_int("CHUNK_OVERLAP_WORDS", 40),
        data_dir=_path("SOLAR_RFI_DATA_DIR", PROJECT_ROOT / "data"),
        database_dir=_path("SOLAR_RFI_DATABASE_DIR", PROJECT_ROOT / "database"),
        logs_dir=_path("SOLAR_RFI_LOGS_DIR", PROJECT_ROOT / "logs"),
    )
    return settings.validate()
