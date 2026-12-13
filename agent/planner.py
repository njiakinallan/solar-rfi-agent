"""Structured planning: intent detection, categorisation and a retrieval plan.

The 12-step RFI workflow is represented explicitly as ``PlanStep`` objects. Each step
records a short, user-facing explanation of what was done (evidence and decisions),
never private chain-of-thought.
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from knowledge_base.taxonomy import classify, find_terms, safety_terms

WORKFLOW_STEPS = [
    "Receive and interpret the question",
    "Identify engineering terminology",
    "Determine technical category",
    "Develop retrieval plan",
    "Search historical RFI records",
    "Search installation manuals",
    "Evaluate retrieved evidence",
    "Compare historical answers",
    "Generate proposed response",
    "Verify response against sources",
    "Assign confidence classification",
    "Determine need for engineering review",
]

INTENT_DRAFT = "draft_response"
INTENT_HISTORY = "search_history"
INTENT_COMPARE = "compare_history"
INTENT_MANUAL = "manual_lookup"
INTENT_GENERAL = "general_question"

_INTENT_PATTERNS = [
    (INTENT_DRAFT, r"\b(draft|prepare|write|help me (?:answer|respond|reply)|respond to|reply to|"
                   r"answer (?:this|the) (?:rfi|contractor)|response to (?:this|the|a) (?:rfi|contractor))\b"),
    (INTENT_COMPARE, r"\b(compare|comparison|differences?|contradict\w*|consistent|inconsisten\w*)\b"),
    (INTENT_HISTORY, r"\b(have we|previously|historical|past rfis?|prior rfis?|similar rfis?|"
                     r"before\b.*\brfi|any rfis?)\b"),
    (INTENT_MANUAL, r"\b(manuals?|procedure|installation guide|documentation|according to|"
                    r"how (?:do|should) (?:we|i) install|specification|spec\b|what does .* say)\b"),
]


@dataclass
class PlanStep:
    number: int
    name: str
    status: str = "pending"  # pending | done | warning | skipped
    detail: str = ""


@dataclass
class RetrievalPlan:
    question: str
    intent: str
    category: str
    secondary_categories: list[str]
    key_terms: list[str]
    rfi_query: str
    manual_query: str
    search_rfis: bool
    search_manuals: bool
    safety_terms: list[str]
    steps: list[PlanStep] = field(default_factory=list)

    def step(self, number: int, status: str, detail: str):
        s = self.steps[number - 1]
        s.status, s.detail = status, detail

    def to_dict(self) -> dict:
        return asdict(self)


def detect_intent(text: str) -> str:
    lower = text.lower()
    for intent, pattern in _INTENT_PATTERNS:
        if re.search(pattern, lower):
            return intent
    # A long message phrased like an RFI ("Is this acceptable?", measured values ...) is a draft request.
    if len(lower.split()) > 35 and "?" in lower:
        return INTENT_DRAFT
    return INTENT_GENERAL


_FILLER = re.compile(
    r"\b(have we (?:ever )?previously answered an rfi (?:concerning|about|on|regarding)|have we previously|"
    r"based on our installation manuals,?|compare the historical responses (?:concerning|about|on)|"
    r"help me draft a response to|this contractor'?s rfi|what is the recommended)\b",
    re.IGNORECASE,
)


def focus_query(text: str) -> str:
    """Remove conversational filler so the search query focuses on the technical subject."""
    cleaned = _FILLER.sub(" ", text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ?.,:")
    return cleaned or text


class Planner:
    def make_plan(self, question: str, intent: str | None = None) -> RetrievalPlan:
        intent = intent or detect_intent(question)
        category, ranked = classify(question)
        terms = find_terms(question)
        safety = safety_terms(question)
        query = focus_query(question)
        plan = RetrievalPlan(
            question=question,
            intent=intent,
            category=category,
            secondary_categories=[c for c, _ in ranked[1:3]],
            key_terms=terms,
            rfi_query=query,
            manual_query=query if not terms else f"{query} ({', '.join(terms[:6])})",
            search_rfis=intent != INTENT_MANUAL,
            search_manuals=intent != INTENT_HISTORY and intent != INTENT_COMPARE,
            safety_terms=safety,
            steps=[PlanStep(i + 1, name) for i, name in enumerate(WORKFLOW_STEPS)],
        )
        if intent == INTENT_DRAFT:  # a draft always uses both knowledge sources
            plan.search_rfis = plan.search_manuals = True
        words = len(question.split())
        plan.step(1, "done", f"Received a {words}-word request; interpreted intent as '{intent.replace('_', ' ')}'.")
        plan.step(2, "done" if terms else "warning",
                  f"Engineering terms: {', '.join(terms[:10])}." if terms
                  else "No specific solar tracker terminology recognised; relying on semantic search.")
        plan.step(3, "done", f"Primary category: {category}"
                  + (f" (also: {', '.join(plan.secondary_categories)})." if plan.secondary_categories else "."))
        sources = [name for flag, name in ((plan.search_rfis, "historical RFIs"),
                                           (plan.search_manuals, "installation manuals")) if flag]
        plan.step(4, "done", f"Search {' and '.join(sources)} for: \"{query[:120]}\"."
                  + (f" Safety-relevant terms detected: {', '.join(safety[:6])}." if safety else ""))
        return plan
