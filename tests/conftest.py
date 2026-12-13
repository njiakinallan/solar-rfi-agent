"""Shared fixtures: an isolated knowledge base built from the synthetic demo data."""
from __future__ import annotations

import json
import sys
import warnings
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
warnings.filterwarnings("ignore", category=DeprecationWarning)

from agent.services import build_services  # noqa: E402
from config.settings import Settings  # noqa: E402
from scripts.load_demo_data import load_demo_data  # noqa: E402


class FakeLLM:
    """Deterministic stand-in for the local Ollama model."""

    model = "fake-test-model"

    def __init__(self, draft: dict | None = None, answer: str = "Answer based on [M1]."):
        self.draft = draft
        self.answer = answer
        self.calls: list[list[dict]] = []

    def chat(self, messages, json_schema=None, temperature=None, max_tokens=None):
        self.calls.append(messages)
        return json.dumps(self.draft) if json_schema else self.answer

    def chat_json(self, messages, schema):
        self.calls.append(messages)
        if self.draft is None:
            raise RuntimeError("no draft configured")
        return self.draft


@pytest.fixture(scope="session")
def services(tmp_path_factory):
    base = tmp_path_factory.mktemp("kb")
    settings = Settings(data_dir=base / "data", database_dir=base / "db", logs_dir=base / "logs").validate()
    svc = build_services(settings)
    results = load_demo_data(svc)
    assert all(r.status == "ingested" for r in results), [r.message for r in results if r.status != "ingested"]
    return svc


@pytest.fixture(scope="session")
def ground_truth():
    return json.loads((ROOT / "data" / "synthetic_examples" / "ground_truth.json").read_text(encoding="utf-8"))
