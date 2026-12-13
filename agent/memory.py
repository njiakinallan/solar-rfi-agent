"""Agent memory.

1. ConversationMemory - context of the current chat session (clearable).
2. Knowledge memory   - document embeddings in ChromaDB (see knowledge_base.vector_store).
3. InteractionStore   - local JSONL record of generated drafts, feedback and approvals.

Feedback is stored for review only; it never modifies the engineering knowledge base.
"""
from __future__ import annotations

import json
import threading
import uuid
from collections import deque
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class ChatTurn:
    role: str  # "user" | "assistant"
    content: str
    timestamp: str


class ConversationMemory:
    def __init__(self, max_turns: int = 12):
        self.max_turns = max_turns
        self._turns: deque[ChatTurn] = deque(maxlen=max_turns * 2)

    def add(self, role: str, content: str):
        self._turns.append(ChatTurn(role, content, utc_now()))

    @property
    def turns(self) -> list[ChatTurn]:
        return list(self._turns)

    def as_messages(self, last_n: int = 6, max_chars: int = 1500) -> list[dict]:
        """Recent turns formatted for the LLM, truncated to keep the prompt small."""
        turns = self.turns[-last_n:]
        return [{"role": t.role, "content": t.content[:max_chars]} for t in turns]

    def last_user_message(self, exclude_current: bool = True) -> str:
        users = [t.content for t in self._turns if t.role == "user"]
        if exclude_current and users:
            users = users[:-1]
        return users[-1] if users else ""

    def clear(self):
        self._turns.clear()

    def __len__(self) -> int:
        return len(self._turns)


class JsonlFile:
    def __init__(self, path: Path):
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    def append(self, record: dict):
        with self._lock, open(self.path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")

    def read(self) -> list[dict]:
        if not self.path.exists():
            return []
        rows = []
        with open(self.path, encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if line:
                    try:
                        rows.append(json.loads(line))
                    except json.JSONDecodeError:
                        continue
        return rows


FEEDBACK_TYPES = {
    "useful": "Marked useful",
    "not_useful": "Marked not useful",
    "correction": "Corrected response",
    "incorrect_reference": "Incorrect document reference",
    "better_match": "Suggested better historical RFI match",
    "comment": "Comment",
}


class InteractionStore:
    """Local record of drafts, feedback, approvals and recent queries."""

    def __init__(self, directory: Path):
        self.drafts = JsonlFile(directory / "drafts.jsonl")
        self.feedback = JsonlFile(directory / "feedback.jsonl")
        self.approvals = JsonlFile(directory / "approvals.jsonl")
        self.queries = JsonlFile(directory / "queries.jsonl")

    @staticmethod
    def new_id(prefix: str = "D") -> str:
        return f"{prefix}-{datetime.now().strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"

    def record_query(self, query: str, intent: str, category: str, results: int):
        self.queries.append({"timestamp": utc_now(), "query": query[:500], "intent": intent,
                             "category": category, "results": results})

    def save_draft(self, draft: dict):
        self.drafts.append({"timestamp": utc_now(), **draft})

    def add_feedback(self, draft_id: str, feedback_type: str, value: str = "", reviewer: str = "") -> dict:
        if feedback_type not in FEEDBACK_TYPES:
            raise ValueError(f"Unknown feedback type {feedback_type!r}")
        record = {"timestamp": utc_now(), "draft_id": draft_id, "type": feedback_type,
                  "value": value, "reviewer": reviewer,
                  "note": "User feedback - not an approved engineering requirement."}
        self.feedback.append(record)
        return record

    def approve(self, draft_id: str, reviewer: str, final_text: str, attestation: bool, comments: str = "") -> dict:
        """Record a human approval. Requires a named reviewer and an explicit attestation."""
        if not reviewer.strip():
            raise ValueError("A reviewer name is required to approve a draft")
        if not attestation:
            raise ValueError("The reviewer must confirm they reviewed the draft and its references")
        if not final_text.strip():
            raise ValueError("The approved response text cannot be empty")
        record = {"timestamp": utc_now(), "draft_id": draft_id, "reviewer": reviewer.strip(),
                  "final_text": final_text, "comments": comments, "status": "APPROVED_BY_HUMAN_REVIEWER"}
        self.approvals.append(record)
        return record

    def draft_status(self, draft_id: str) -> str:
        return "APPROVED_BY_HUMAN_REVIEWER" if any(
            a["draft_id"] == draft_id for a in self.approvals.read()) else "DRAFT_PENDING_REVIEW"

    def recent_queries(self, n: int = 10) -> list[dict]:
        return self.queries.read()[-n:][::-1]
