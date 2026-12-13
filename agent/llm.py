"""Minimal client for a LOCAL Ollama server (http://localhost:11434).

Cloud models (``*-cloud`` tags) and non-local hosts are refused so that the project can
never silently fall back to a hosted or paid inference service.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

import requests

from config.settings import ConfigurationError, is_cloud_model, is_local_url


class OllamaError(RuntimeError):
    pass


@dataclass
class OllamaStatus:
    connected: bool
    version: str = ""
    models: list[str] | None = None
    model_available: bool = False
    cloud_models_hidden: int = 0
    error: str = ""


class OllamaClient:
    def __init__(self, host: str, model: str, temperature: float = 0.1, num_ctx: int = 8192,
                 max_tokens: int = 1200, timeout_s: int = 300):
        if not is_local_url(host):
            raise ConfigurationError(f"Refusing non-local Ollama host {host!r}")
        if is_cloud_model(model):
            raise ConfigurationError(f"Refusing Ollama cloud model {model!r}; use a local model")
        self.host = host.rstrip("/")
        self.model = model
        self.temperature = temperature
        self.num_ctx = num_ctx
        self.max_tokens = max_tokens
        self.timeout_s = timeout_s

    # -- discovery ------------------------------------------------------------
    @staticmethod
    def _is_local_entry(entry: dict) -> bool:
        name = entry.get("name") or entry.get("model") or ""
        return not (is_cloud_model(name) or entry.get("remote_host") or entry.get("remote_model"))

    def list_models(self) -> tuple[list[str], int]:
        """Return (local model names, number of cloud models hidden)."""
        response = requests.get(f"{self.host}/api/tags", timeout=5)
        response.raise_for_status()
        entries = response.json().get("models", [])
        local = sorted(e.get("name", "") for e in entries if self._is_local_entry(e))
        return local, len(entries) - len(local)

    def status(self) -> OllamaStatus:
        try:
            version = requests.get(f"{self.host}/api/version", timeout=3).json().get("version", "")
            models, hidden = self.list_models()
        except requests.RequestException as exc:
            return OllamaStatus(False, error=f"Ollama is not reachable at {self.host} ({exc.__class__.__name__}).")
        except ValueError as exc:
            return OllamaStatus(False, error=f"Unexpected response from Ollama: {exc}")
        wanted = self.model if ":" in self.model else f"{self.model}:latest"
        available = self.model in models or wanted in models
        return OllamaStatus(True, version, models, available, hidden)

    # -- generation -----------------------------------------------------------
    def chat(self, messages: list[dict], json_schema: dict | None = None, temperature: float | None = None,
             max_tokens: int | None = None) -> str:
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": {
                "temperature": self.temperature if temperature is None else temperature,
                "num_ctx": self.num_ctx,
                "num_predict": max_tokens or self.max_tokens,
            },
        }
        if json_schema is not None:
            payload["format"] = json_schema
        try:
            response = requests.post(f"{self.host}/api/chat", json=payload, timeout=self.timeout_s)
        except requests.RequestException as exc:
            raise OllamaError(f"Could not reach local Ollama at {self.host}: {exc}") from exc
        if response.status_code == 404:
            raise OllamaError(f"Model {self.model!r} is not installed. Run: ollama pull {self.model}")
        if response.status_code >= 400:
            raise OllamaError(f"Ollama error {response.status_code}: {response.text[:300]}")
        data = response.json()
        content = (data.get("message") or {}).get("content", "")
        if not content.strip():
            raise OllamaError("Ollama returned an empty response")
        return content

    def chat_json(self, messages: list[dict], schema: dict) -> dict:
        raw = self.chat(messages, json_schema=schema)
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            start, end = raw.find("{"), raw.rfind("}")
            if start >= 0 and end > start:
                try:
                    return json.loads(raw[start:end + 1])
                except json.JSONDecodeError:
                    pass
            raise OllamaError("The local model did not return valid JSON")
