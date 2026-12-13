"""Tools for historical RFIs: search, similarity, comparison and metadata extraction."""
from __future__ import annotations

import re

from agent.governance import (
    CONFLICT_RELEVANCE,
    decision_polarity,
    detect_contradictory_rfis,
    detect_outdated_history,
    detect_revision_conflicts,
    extract_numeric_values,
    format_evidence,
    validate_citations,
)
from config.agent_instructions import COMPARE_TASK, SYSTEM_PROMPT, UNTRUSTED_SOURCE_NOTICE
from knowledge_base.document_processor import parse_labelled_fields
from knowledge_base.retrieval import RetrievedChunk
from knowledge_base.taxonomy import classify, find_terms, safety_terms
from tools.base import ToolContext, tool, where_from_filters
from tools.manual_search import other_revisions_of_sections


@tool("Semantic + keyword search of the historical RFI collection.",
      {"query": "str - free-text question or RFI text", "k": "int - max results",
       "filters": "dict - exact-match metadata filters, e.g. {'category': 'Foundations & Piles'}"},
      "list[RetrievedChunk] - RFI records with score and citation")
def search_historical_rfis(ctx: ToolContext, query: str, k: int | None = None, filters: dict | None = None,
                           min_score: float | None = None) -> list[RetrievedChunk]:
    return ctx.retriever.search_rfis(query, k, where_from_filters(filters), min_score)


@tool("Find historical RFIs that ask a similar question to a new RFI.",
      {"rfi_text": "str - the new RFI question", "k": "int - max results",
       "exclude_rfi_number": "str - RFI number to exclude (e.g. the RFI itself)"},
      "list[dict] - rfi_number, subject, project, date, similarity, response, citation")
def identify_similar_rfis(ctx: ToolContext, rfi_text: str, k: int = 5, exclude_rfi_number: str = "",
                          min_score: float | None = None) -> list[dict]:
    hits = ctx.retriever.search_rfis(rfi_text, k + 1, min_score=min_score)
    rows = []
    for hit in hits:
        m = hit.metadata
        if exclude_rfi_number and m.get("rfi_number") == exclude_rfi_number:
            continue
        rows.append({
            "id": hit.id, "rfi_number": m.get("rfi_number", ""), "subject": m.get("subject", ""),
            "project": m.get("project_name", ""), "date": m.get("date", ""), "category": m.get("category", ""),
            "similarity": round(hit.score, 3), "question": m.get("question", ""), "response": m.get("response", ""),
            "citation": hit.citation(),
        })
    return rows[:k]


@tool("Compare historical responses on a topic: decisions, stated values, contradictions and "
      "responses that relied on superseded manual revisions.",
      {"topic": "str - subject to compare", "rfi_hits": "list[RetrievedChunk] - optional pre-retrieved RFIs",
       "manual_hits": "list[RetrievedChunk] - optional manual chunks used to detect outdated history",
       "use_llm": "bool - add a short narrative summary from the local LLM"},
      "dict - rows, conflicts, outdated, summary")
def compare_historical_responses(ctx: ToolContext, topic: str, rfi_hits: list[RetrievedChunk] | None = None,
                                 manual_hits: list[RetrievedChunk] | None = None, use_llm: bool = True,
                                 k: int = 6) -> dict:
    hits = rfi_hits if rfi_hits is not None else ctx.retriever.search_rfis(topic, k)
    if manual_hits is None:
        manual_hits = ctx.retriever.search_manuals(topic, 4)
    rows = []
    for i, hit in enumerate(hits, start=1):
        m = hit.metadata
        rows.append({
            "tag": f"H{i}", "rfi_number": m.get("rfi_number", ""), "date": m.get("date", ""),
            "project": m.get("project_name", ""), "subject": m.get("subject", ""),
            "decision": decision_polarity(m.get("response", "")),
            "stated_values": ", ".join(v.raw for v in extract_numeric_values(m.get("response", ""))),
            "response": m.get("response", ""), "similarity": round(hit.score, 3), "citation": hit.citation(),
        })
    rows.sort(key=lambda r: r["date"])
    conflicts = detect_contradictory_rfis([h for h in hits if h.score >= CONFLICT_RELEVANCE])
    revision_conflicts = detect_revision_conflicts(manual_hits + other_revisions_of_sections(ctx, manual_hits))
    outdated = detect_outdated_history(hits, revision_conflicts)
    summary, llm_error = "", ""
    if use_llm and ctx.llm and hits:
        tags = {f"H{i}": h for i, h in enumerate(hits, start=1)}
        evidence, _ = format_evidence(tags)
        try:
            raw = ctx.llm.chat([
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": COMPARE_TASK.format(topic=topic, notice=UNTRUSTED_SOURCE_NOTICE,
                                                                evidence=evidence)},
            ], max_tokens=600)
            summary, _, _ = validate_citations(raw, set(tags))
        except Exception as exc:  # LLM is optional for comparison
            llm_error = str(exc)
    if not summary:
        decisions = {}
        for r in rows:
            decisions.setdefault(r["decision"], []).append(r["rfi_number"])
        summary = "; ".join(f"{d}: {', '.join(n)}" for d, n in decisions.items()) or "No historical RFIs found."
    return {"topic": topic, "rows": rows, "conflicts": conflicts, "revision_conflicts": revision_conflicts,
            "outdated": outdated,
            "summary": summary, "llm_error": llm_error}


_MEASURE_CONTEXT = re.compile(r"\b(row|rows|block|pile|piles|inverter|string|array|section|area)\s*#?\s*([\w\-]+)",
                              re.IGNORECASE)
_MODEL_RE = re.compile(r"\b(?:model|tracker|product)\s*[:#]?\s*([A-Z]{1,5}-?\d[\w\-]*)", re.IGNORECASE)


@tool("Extract structured metadata from a pasted RFI (labelled fields, measurements, locations, terms).",
      {"rfi_text": "str - the RFI as received"},
      "dict - rfi_number, project_name, contractor, subject, question, date, category, key_terms, "
      "measurements, locations, product_model, safety_terms")
def extract_rfi_metadata(rfi_text: str) -> dict:
    fields = parse_labelled_fields(rfi_text)
    question = fields.get("question") or rfi_text.strip()
    category, _ = classify(rfi_text)
    model = _MODEL_RE.search(rfi_text)
    return {
        "rfi_number": fields.get("rfi_number", ""),
        "project_name": fields.get("project_name", ""),
        "contractor": fields.get("contractor", ""),
        "subject": fields.get("subject", "") or question.split("?")[0][:90],
        "question": question,
        "date": fields.get("date", ""),
        "category": fields.get("category", "") or category,
        "key_terms": find_terms(rfi_text),
        "measurements": [v.raw for v in extract_numeric_values(rfi_text)],
        "locations": sorted({f"{m.group(1).title()} {m.group(2)}" for m in _MEASURE_CONTEXT.finditer(rfi_text)
                             if any(ch.isdigit() for ch in m.group(2))}),
        "product_model": model.group(1) if model else "",
        "safety_terms": safety_terms(rfi_text),
    }
