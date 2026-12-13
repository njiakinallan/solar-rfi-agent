"""RFI draft generation (sections A-H) and missing-information detection."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from agent.governance import (
    find_unknown_rfi_numbers,
    find_unsupported_claims,
    format_evidence,
    infer_citations,
    tag_evidence,
    validate_citations,
)
from config.agent_instructions import (
    DRAFT_DISCLAIMER,
    DRAFT_JSON_SCHEMA,
    RFI_DRAFT_TASK,
    SYSTEM_PROMPT,
    UNTRUSTED_SOURCE_NOTICE,
)
from knowledge_base.retrieval import RetrievedChunk
from tools.base import ToolContext, tool


@dataclass
class GeneratedContent:
    interpretation: str
    technical_assessment: str
    proposed_response: str
    assumptions: list[str]
    missing_information: list[str]
    cited_tags: list[str]
    invalid_citations: list[str]
    unsupported_claims: list[str]
    unknown_rfi_numbers: list[str]
    injection_warnings: list[dict]
    llm_used: bool
    llm_error: str = ""


@dataclass
class RFIDraft:
    draft_id: str
    created_at: str
    model: str
    rfi_text: str
    metadata: dict
    category: str
    interpretation: str                      # A
    historical_rfis: list[dict]              # B
    documentation: list[dict]                # C
    technical_assessment: str                # D
    proposed_response: str                   # E
    references: dict                         # F  {"cited": [...], "retrieved_not_cited": [...]}
    confidence: dict                         # G
    review: dict                             # H
    flags: dict = field(default_factory=dict)
    plan_steps: list[dict] = field(default_factory=list)
    value_comparison: list[dict] = field(default_factory=list)
    status: str = "DRAFT_PENDING_REVIEW"
    disclaimer: str = DRAFT_DISCLAIMER

    def to_dict(self) -> dict:
        return asdict(self)

    def to_markdown(self) -> str:
        lines = [f"# RFI Draft Response - {self.draft_id}", "", f"> **{self.disclaimer}**", "",
                 f"*Generated {self.created_at} with local model `{self.model}`. Status: {self.status}.*", ""]
        lines += ["## A. RFI Interpretation", self.interpretation, ""]
        lines += ["## B. Relevant Historical RFIs"]
        if self.historical_rfis:
            for h in self.historical_rfis:
                lines.append(f"- **[{h['tag']}] RFI {h['rfi_number']}** - {h['subject']} ({h['project']}, {h['date']}; "
                             f"similarity {h['score']:.2f})")
                lines.append(f"  - Question: {h['question']}")
                lines.append(f"  - Historical response: {h['response']}")
        else:
            lines.append("- No sufficiently similar historical RFIs were found.")
        lines += ["", "## C. Relevant Technical Documentation"]
        if self.documentation:
            for d in self.documentation:
                latest = "" if d.get("is_latest_revision", True) else " - *older revision*"
                if d.get("referenced_by"):
                    latest += f" - cited by RFI {d['referenced_by']}"
                lines.append(f"- **[{d['tag']}] {d['title']}**, Rev {d['revision'] or '?'}, Section "
                             f"{d['section_number'] or '-'} {d['section_title']}, page {d['page'] or 'n/a'} "
                             f"({d['source']}; relevance {d['score']:.2f}){latest}")
                lines.append(f"  - Excerpt: {d['excerpt']}")
        else:
            lines.append("- No relevant installation manual sections were found.")
        lines += ["", "## D. Technical Assessment", self.technical_assessment, ""]
        if self.value_comparison:
            lines += ["**Values for reviewer comparison** (RFI vs. documentation; no automatic judgement):",
                      "", "| Source | RFI values | Documented values |", "|---|---|---|"]
            lines += [f"| [{v['tag']}] {v['source']} | {v['rfi_values']} | {v['documented_values']} |"
                      for v in self.value_comparison]
            lines.append("")
        notes = self.flags.get("governance_notes", [])
        if notes:
            lines += ["**Governance notes:**"] + [f"- {n}" for n in notes] + [""]
        lines += ["## E. Proposed Engineering Response (DRAFT)", self.proposed_response, ""]
        lines += ["## F. Supporting References"]
        for ref in self.references.get("cited", []):
            lines.append(f"- [{ref['tag']}] {ref['citation']}")
        if not self.references.get("cited"):
            lines.append("- No references were cited in the proposed response.")
        if self.references.get("retrieved_not_cited"):
            lines.append("- Retrieved but not cited: " + "; ".join(
                f"[{r['tag']}] {r['citation']}" for r in self.references["retrieved_not_cited"]))
        lines += ["", "## G. Confidence Classification",
                  f"**{self.confidence['level']}** (score {self.confidence['score']}/100)"]
        lines += [f"- {r}" for r in self.confidence.get("rationale", [])]
        lines += ["", "## H. Engineering Review",
                  "- Human approval required before release: **YES (always)**",
                  f"- Additional engineering review recommended: **{'YES' if self.review['additional_engineering_review'] else 'NO'}**"]
        lines += [f"- {r}" for r in self.review.get("reasons", [])]
        missing = self.flags.get("missing_information", [])
        if missing:
            lines += ["", "### Missing Information"] + [f"- {m}" for m in missing]
        if self.flags.get("unsupported_claims"):
            lines += ["", "### Unsupported Values (not found in any source)"] + [
                f"- {c}" for c in self.flags["unsupported_claims"]]
        if self.flags.get("assumptions"):
            lines += ["", "### Assumptions"] + [f"- {a}" for a in self.flags["assumptions"]]
        return "\n".join(lines)


def _excerpt(text: str, n: int = 320) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0] + " ..."


def _fallback_content(rfi_text: str, tags: dict[str, RetrievedChunk]) -> dict:
    """Deterministic evidence summary used when the local LLM is unavailable."""
    question = " ".join(rfi_text.split())
    sentences = re.split(r"(?<=[.?!])\s+", question)
    interpretation = "The contractor asks: " + " ".join(sentences[:2])[:400]
    manual_tags = [t for t in tags if t.startswith("M")]
    rfi_tags = [t for t in tags if t.startswith("H")]
    assessment = []
    for t in manual_tags[:3]:
        assessment.append(f"[{t}] {tags[t].citation()} states: \"{_excerpt(tags[t].text, 260)}\"")
    for t in rfi_tags[:3]:
        m = tags[t].metadata
        assessment.append(f"[{t}] Historical RFI {m.get('rfi_number')} ({m.get('date', 'n.d.')}) was answered: "
                          f"\"{_excerpt(m.get('response', ''), 260)}\"")
    if tags:
        best = manual_tags[0] if manual_tags else rfi_tags[0]
        quote = tags[best].text if best.startswith("M") else tags[best].metadata.get("response", "")
        proposed = (f"Evidence summary prepared without the local language model. The most relevant reference is "
                    f"[{best}] {tags[best].citation()}, which states: \"{_excerpt(quote, 400)}\" The reviewing "
                    "engineer must confirm that this reference applies to the conditions described in the RFI "
                    "before any response is issued.")
    else:
        proposed = ("Additional information is required. No relevant historical RFI or installation manual section "
                    "was found in the knowledge base, so no technical response can be proposed.")
    return {"interpretation": interpretation,
            "technical_assessment": "\n".join(f"- {a}" for a in assessment) or "No supporting evidence was found.",
            "proposed_response": proposed, "assumptions": [], "missing_information": []}


@tool("Generate draft sections (interpretation, assessment, proposed response) from tagged evidence with the "
      "local LLM, then validate citations and numeric claims against the sources.",
      {"rfi_text": "str", "rfi_hits": "list[RetrievedChunk]", "manual_hits": "list[RetrievedChunk]",
       "category": "str", "use_llm": "bool"},
      "GeneratedContent - text sections plus cited tags, invalid citations, unsupported claims, injection warnings")
def generate_rfi_draft(ctx: ToolContext, rfi_text: str, rfi_hits: list[RetrievedChunk],
                       manual_hits: list[RetrievedChunk], category: str = "", use_llm: bool = True
                       ) -> GeneratedContent:
    tags, _ = tag_evidence(rfi_hits, manual_hits)
    evidence, injection_warnings = format_evidence(tags)
    content, llm_used, llm_error = None, False, ""
    if use_llm and ctx.llm is not None and tags:
        prompt = RFI_DRAFT_TASK.format(rfi_text=rfi_text.strip()[:4000], notice=UNTRUSTED_SOURCE_NOTICE,
                                       evidence=evidence, category=category or "General")
        try:
            content = ctx.llm.chat_json([{"role": "system", "content": SYSTEM_PROMPT},
                                         {"role": "user", "content": prompt}], DRAFT_JSON_SCHEMA)
            llm_used = True
        except Exception as exc:
            llm_error = str(exc)
    if not content:
        content = _fallback_content(rfi_text, tags)

    def as_list(value) -> list[str]:
        if isinstance(value, list):
            return [str(v).strip() for v in value if str(v).strip()]
        return [value.strip()] if isinstance(value, str) and value.strip() else []

    valid = set(tags)
    interpretation, bad1, _ = validate_citations(str(content.get("interpretation", "")), valid)
    assessment, bad2, cited2 = validate_citations(str(content.get("technical_assessment", "")), valid)
    proposed, bad3, cited3 = validate_citations(str(content.get("proposed_response", "")), valid)
    assessment, inferred2 = infer_citations(assessment, tags)
    proposed, inferred3 = infer_citations(proposed, tags)
    cited = list(dict.fromkeys(cited3 + inferred3 + cited2 + inferred2))
    supporting_texts = [rfi_text] + [h.text for h in tags.values()]
    unsupported = find_unsupported_claims(f"{assessment}\n{proposed}", supporting_texts)
    known_numbers = {h.metadata.get("rfi_number", "") for h in rfi_hits}
    known_numbers |= set(re.findall(r"\b[A-Z]{1,5}-\d{2,6}\b", rfi_text))
    unknown_rfis = find_unknown_rfi_numbers(f"{assessment}\n{proposed}", known_numbers)
    return GeneratedContent(
        interpretation=interpretation.strip(), technical_assessment=assessment.strip(),
        proposed_response=proposed.strip(), assumptions=as_list(content.get("assumptions")),
        missing_information=as_list(content.get("missing_information")), cited_tags=cited,
        invalid_citations=list(dict.fromkeys(bad1 + bad2 + bad3)), unsupported_claims=unsupported,
        unknown_rfi_numbers=unknown_rfis, injection_warnings=injection_warnings, llm_used=llm_used,
        llm_error=llm_error,
    )


_ATTACHMENT_RE = re.compile(r"\b(attached|attachment|see photo|photos?|picture|sketch|drawing attached|enclosed)\b",
                            re.IGNORECASE)
_LOCATION_RE = re.compile(r"\b(row|rows|block|blocks|pile|piles|section|array|area|inverter|string)\s*#?\s*[\w\-]*\d",
                          re.IGNORECASE)
_DEVIATION_RE = re.compile(r"\b(out of|exceed\w*|deviat\w*|offset|tolerance|misalign\w*|clearance|gap|damage\w*|"
                           r"higher|lower|below|above|displaced|rotated)\b", re.IGNORECASE)
_VALUE_RE = re.compile(r"\d")


@tool("Identify information missing from an RFI that an engineer would need to respond.",
      {"rfi_text": "str", "metadata": "dict - output of extract_rfi_metadata",
       "rfi_hits": "list[RetrievedChunk]", "manual_hits": "list[RetrievedChunk]",
       "llm_missing": "list[str] - items suggested by the LLM"},
      "list[str] - missing information items")
def flag_missing_information(rfi_text: str, metadata: dict, rfi_hits: list[RetrievedChunk],
                             manual_hits: list[RetrievedChunk], llm_missing: list[str] | None = None,
                             min_evidence: float = 0.40) -> list[str]:
    missing: list[str] = []
    words = len(rfi_text.split())
    if words < 8:
        missing.append("The RFI is very short; a full description of the condition and the question is required.")
    if _DEVIATION_RE.search(rfi_text) and not metadata.get("measurements"):
        missing.append("Measured field values (actual dimensions, deviations or areas with units) are not provided.")
    if _DEVIATION_RE.search(rfi_text) and not _LOCATION_RE.search(rfi_text):
        missing.append("Location of the condition (block / row / pile identification) is not specified.")
    if _ATTACHMENT_RE.search(rfi_text):
        missing.append("The RFI references photos or attachments that are not available to the assistant.")
    titles = {(h.metadata.get("product_model") or h.metadata.get("title")) for h in manual_hits}
    if len(titles) > 1 and not metadata.get("product_model"):
        missing.append("Tracker / product model is not stated; several product documents matched.")
    if metadata.get("safety_terms") and re.search(r"\b(soil|refusal|embedment|pull|geotech)", rfi_text, re.IGNORECASE):
        missing.append("Geotechnical data and pile test results relevant to the location are needed for review.")
    best = max([h.score for h in rfi_hits + manual_hits], default=0.0)
    if best < min_evidence:
        missing.append("No historical RFI or manual section in the knowledge base addresses this question; "
                       "applicable project documents or manufacturer guidance are required.")
    for item in llm_missing or []:
        if item and all(item.lower()[:40] not in m.lower() for m in missing):
            missing.append(item.strip())
    return missing[:10]
