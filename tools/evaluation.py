"""Confidence classification tool and retrieval/response quality metrics."""
from __future__ import annotations

from knowledge_base.retrieval import RetrievedChunk
from tools.base import tool

# Calibrated on the synthetic evaluation set with all-MiniLM-L6-v2 + keyword re-ranking.
STRONG_RFI = 0.62
STRONG_MANUAL = 0.50
MIN_EVIDENCE = 0.40


@tool("Classify a draft as HIGH / MEDIUM / LOW confidence from evidence strength and governance findings.",
      {"rfi_hits": "list[RetrievedChunk]", "manual_hits": "list[RetrievedChunk]",
       "conflicts": "list[dict] - contradictions / revision conflicts",
       "unsupported_claims": "list[str] - numeric values not found in sources",
       "missing_information": "list[str]", "llm_used": "bool"},
      "dict - level (HIGH|MEDIUM|LOW), score (0-100), rationale (list[str])")
def evaluate_response_confidence(rfi_hits: list[RetrievedChunk], manual_hits: list[RetrievedChunk],
                                 conflicts: list[dict] | None = None, unsupported_claims: list[str] | None = None,
                                 missing_information: list[str] | None = None, llm_used: bool = True) -> dict:
    conflicts = conflicts or []
    unsupported = unsupported_claims or []
    missing = missing_information or []
    best_rfi = max((h.score for h in rfi_hits), default=0.0)
    best_manual = max((h.score for h in manual_hits), default=0.0)
    strong_rfis = [h for h in rfi_hits if h.score >= STRONG_RFI]
    rationale = [
        f"Best historical RFI match: {best_rfi:.2f} ({len(strong_rfis)} strong match(es)).",
        f"Best installation manual match: {best_manual:.2f}.",
    ]
    score = 100 * (0.5 * best_rfi + 0.5 * best_manual)
    score -= 15 * len(conflicts) + 10 * len(unsupported) + 5 * len(missing)
    score = max(0.0, min(100.0, score))

    if best_rfi < MIN_EVIDENCE and best_manual < MIN_EVIDENCE:
        level = "LOW"
        rationale.append("Insufficient evidence: no sufficiently relevant RFI or manual section was found.")
    elif conflicts:
        level = "LOW"
        rationale.append(f"Conflicting documentation or historical responses ({len(conflicts)}).")
    elif len(unsupported) > 2:
        level = "LOW"
        rationale.append(f"{len(unsupported)} values in the draft are not supported by the sources.")
    elif best_rfi >= STRONG_RFI and best_manual >= STRONG_MANUAL and not unsupported and not missing:
        level = "HIGH"
        rationale.append("Strong supporting documentation and closely matching historical examples.")
    else:
        level = "MEDIUM"
        reasons = []
        if best_rfi < STRONG_RFI:
            reasons.append("no closely matching historical RFI")
        if best_manual < STRONG_MANUAL:
            reasons.append("manual evidence is only partially relevant")
        if unsupported:
            reasons.append("some values are not found in the sources")
        if missing:
            reasons.append("some information is missing from the RFI")
        rationale.append("Relevant evidence exists, but interpretation is required"
                         + (f" ({'; '.join(reasons)})." if reasons else "."))
    if not llm_used:
        rationale.append("The local LLM was not used; the draft is an evidence summary only.")
        if level == "HIGH":
            level = "MEDIUM"
    return {"level": level, "score": round(score, 1), "rationale": rationale}


# ---------------------------------------------------------------------------
# Metrics used by the evaluation framework
# ---------------------------------------------------------------------------

def hit_at_k(retrieved: list[str], expected: list[str], k: int) -> float:
    if not expected:
        return 1.0 if not retrieved[:k] else 0.0
    return 1.0 if set(retrieved[:k]) & set(expected) else 0.0


def recall_at_k(retrieved: list[str], expected: list[str], k: int) -> float:
    if not expected:
        return 1.0
    return len(set(retrieved[:k]) & set(expected)) / len(set(expected))


def reciprocal_rank(retrieved: list[str], expected: list[str]) -> float:
    for rank, item in enumerate(retrieved, start=1):
        if item in expected:
            return 1.0 / rank
    return 0.0


def field_accuracy(extracted: dict, truth: dict, fields: list[str]) -> tuple[int, int, list[str]]:
    """Count exact (case/space-insensitive) field matches. Returns (correct, total, mismatched fields)."""
    def norm(v):
        return " ".join(str(v or "").lower().split())
    correct, mismatched = 0, []
    for f in fields:
        if norm(extracted.get(f)) == norm(truth.get(f)):
            correct += 1
        else:
            mismatched.append(f)
    return correct, len(fields), mismatched
