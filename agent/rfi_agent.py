"""The Solar Construction RFI agent: plans, calls tools, applies governance and records results."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from agent.governance import (
    CONFLICT_RELEVANCE,
    AuditLog,
    assess_engineering_review,
    compare_measured_values,
    detect_contradictory_rfis,
    detect_outdated_history,
    detect_revision_conflicts,
    find_unsupported_claims,
    format_evidence,
    latest_revisions,
    tag_evidence,
    validate_citations,
)
from agent.llm import OllamaClient
from agent.memory import ConversationMemory, InteractionStore, utc_now
from agent.planner import (
    INTENT_COMPARE,
    INTENT_DRAFT,
    INTENT_HISTORY,
    INTENT_MANUAL,
    Planner,
    RetrievalPlan,
)
from config.agent_instructions import QA_TASK, SYSTEM_PROMPT, UNTRUSTED_SOURCE_NOTICE
from config.settings import Settings
from knowledge_base.retrieval import RetrievedChunk, Retriever
from tools import (
    ToolContext,
    compare_historical_responses,
    evaluate_response_confidence,
    extract_rfi_metadata,
    flag_missing_information,
    generate_rfi_draft,
    search_all_documents,
    search_historical_rfis,
    search_installation_manuals,
)
from tools.manual_search import merge_manual_hits, other_revisions_of_sections, sections_referenced_by_rfis
from tools.response_generator import RFIDraft, _excerpt


@dataclass
class AgentResponse:
    kind: str
    markdown: str
    draft: RFIDraft | None = None
    sources: list[dict] = field(default_factory=list)
    plan: dict = field(default_factory=dict)
    flags: list[str] = field(default_factory=list)


def _mark_unsupported(text: str, unsupported: list[str]) -> str:
    for raw in unsupported:
        text = re.sub(re.escape(raw) + r"(?!\s*\[UNVERIFIED\])", f"{raw} [UNVERIFIED]", text)
    return text


class RFIAgent:
    def __init__(self, settings: Settings, retriever: Retriever, llm: OllamaClient | None,
                 interactions: InteractionStore, audit: AuditLog, memory: ConversationMemory | None = None):
        self.settings = settings
        self.ctx = ToolContext(settings, retriever, llm)
        self.planner = Planner()
        self.interactions = interactions
        self.audit = audit
        self.memory = memory or ConversationMemory()

    @property
    def model_name(self) -> str:
        return self.ctx.llm.model if self.ctx.llm else "none (LLM unavailable)"

    # ------------------------------------------------------------------
    # RFI draft workflow (12 steps)
    # ------------------------------------------------------------------
    def draft_rfi(self, rfi_text: str, metadata_overrides: dict | None = None, use_llm: bool = True) -> RFIDraft:
        rfi_text = rfi_text.strip()
        if not rfi_text:
            raise ValueError("RFI text is empty")
        metadata = extract_rfi_metadata(rfi_text)
        metadata.update({k: v for k, v in (metadata_overrides or {}).items() if v})
        subject = metadata.get("subject", "")
        question = metadata.get("question", "")
        query = (question if subject and question.startswith(subject[:40]) else
                 " ".join(filter(None, [subject, question])))[:2000] or rfi_text
        plan = self.planner.make_plan(query, INTENT_DRAFT)
        plan.safety_terms = sorted(set(plan.safety_terms) | set(metadata.get("safety_terms", [])))

        # Steps 5-6: retrieval
        rfi_hits = search_historical_rfis(self.ctx, query, self.settings.top_k_rfis + 1)
        if metadata.get("rfi_number"):
            rfi_hits = [h for h in rfi_hits if h.metadata.get("rfi_number") != metadata["rfi_number"]]
        rfi_hits = rfi_hits[: self.settings.top_k_rfis]
        manual_hits = merge_manual_hits(
            search_installation_manuals(self.ctx, plan.manual_query, self.settings.top_k_manuals),
            sections_referenced_by_rfis(self.ctx, rfi_hits), self.settings.top_k_manuals)
        plan.step(5, "done" if rfi_hits else "warning",
                  f"{len(rfi_hits)} historical RFI(s) above the relevance threshold"
                  + (f"; best match RFI {rfi_hits[0].metadata.get('rfi_number')} ({rfi_hits[0].score:.2f})." if rfi_hits else "."))
        plan.step(6, "done" if manual_hits else "warning",
                  f"{len(manual_hits)} manual section(s) retrieved"
                  + (f"; best match {manual_hits[0].citation()} ({manual_hits[0].score:.2f})." if manual_hits else "."))

        # Step 7: evaluate evidence, including other revisions of the retrieved sections
        best_manual = max((h.score for h in manual_hits), default=0.0)
        focus_hits = [h for h in manual_hits if h.score >= best_manual - 0.15]  # sections that drive the answer
        siblings = other_revisions_of_sections(self.ctx, focus_hits)
        revision_conflicts = detect_revision_conflicts(focus_hits + siblings)
        conflicted = {(c["title"], c["section"]) for c in revision_conflicts}
        manual_evidence = manual_hits + [s for s in siblings
                                         if (s.metadata.get("title"), s.metadata.get("section_number")) in conflicted]
        plan.step(7, "warning" if revision_conflicts else "done",
                  f"Evidence strength - RFIs: {max((h.score for h in rfi_hits), default=0):.2f}, manuals: "
                  f"{max((h.score for h in manual_hits), default=0):.2f}. "
                  f"{len(revision_conflicts)} revision conflict(s).")

        # Step 8: compare historical answers
        contradictions = detect_contradictory_rfis([h for h in rfi_hits if h.score >= CONFLICT_RELEVANCE])
        outdated = detect_outdated_history(rfi_hits, revision_conflicts)
        plan.step(8, "warning" if contradictions else "done",
                  f"{len(contradictions)} contradictory historical response pair(s); "
                  f"{len(outdated)} response(s) relied on an older manual revision.")

        # Step 9: generate
        content = generate_rfi_draft(self.ctx, rfi_text, rfi_hits, manual_evidence, plan.category, use_llm)
        plan.step(9, "done" if content.llm_used else "warning",
                  f"Draft generated with local model {self.model_name}." if content.llm_used else
                  "Local LLM unavailable or disabled; produced an evidence summary instead"
                  + (f" ({content.llm_error[:120]})." if content.llm_error else "."))

        # Step 10: verify
        proposed = _mark_unsupported(content.proposed_response, content.unsupported_claims)
        assessment = _mark_unsupported(content.technical_assessment, content.unsupported_claims)
        issues = len(content.unsupported_claims) + len(content.invalid_citations) + len(content.unknown_rfi_numbers)
        plan.step(10, "warning" if issues else "done",
                  f"Citations used: {', '.join(content.cited_tags) or 'none'}. Unsupported values: "
                  f"{', '.join(content.unsupported_claims) or 'none'}. Invalid citations removed: "
                  f"{', '.join(content.invalid_citations) or 'none'}.")

        # Step 11: confidence
        missing = flag_missing_information(rfi_text, metadata, rfi_hits, manual_hits, content.missing_information)
        conflicts = contradictions + revision_conflicts
        confidence = evaluate_response_confidence(rfi_hits, manual_hits, conflicts, content.unsupported_claims,
                                                  missing, content.llm_used)
        plan.step(11, "done", f"Confidence {confidence['level']} (score {confidence['score']}).")

        # Step 12: engineering review
        review = assess_engineering_review(rfi_text, confidence["level"], conflicts, content.unsupported_claims, missing)
        plan.step(12, "warning" if review.additional_engineering_review else "done",
                  "Additional engineering review recommended." if review.additional_engineering_review
                  else "Standard reviewer approval required.")

        tags, _ = tag_evidence(rfi_hits, manual_evidence)
        latest = latest_revisions(manual_evidence)
        value_comparison = compare_measured_values(question or rfi_text,
                                                   {t: h for t, h in tags.items() if not h.is_rfi})
        historical = [{
            "tag": t, "id": h.id, "rfi_number": h.metadata.get("rfi_number", ""), "subject": h.metadata.get("subject", ""),
            "project": h.metadata.get("project_name", ""), "date": h.metadata.get("date", ""), "score": round(h.score, 3),
            "question": h.metadata.get("question", ""), "response": h.metadata.get("response", ""),
            "category": h.metadata.get("category", ""), "citation": h.citation(),
        } for t, h in tags.items() if h.is_rfi]
        documentation = [{
            "tag": t, "id": h.id, "doc_id": h.metadata.get("doc_id", ""), "title": h.metadata.get("title", ""),
            "manufacturer": h.metadata.get("manufacturer", ""), "product_model": h.metadata.get("product_model", ""),
            "revision": h.metadata.get("revision", ""), "section_number": h.metadata.get("section_number", ""),
            "section_title": h.metadata.get("section_title", ""), "page": h.metadata.get("page", ""),
            "source": h.metadata.get("source", ""), "score": round(h.score, 3), "excerpt": _excerpt(h.text),
            "citation": h.citation(), "referenced_by": h.metadata.get("referenced_by", ""),
            "is_latest_revision": latest.get(h.metadata.get("title", "")) == h.metadata.get("revision", ""),
        } for t, h in tags.items() if not h.is_rfi]
        cited = [{"tag": t, "citation": tags[t].citation()} for t in content.cited_tags if t in tags]
        not_cited = [{"tag": t, "citation": h.citation()} for t, h in tags.items() if t not in content.cited_tags]

        notes = [c["detail"] for c in conflicts] + [o["detail"] for o in outdated]
        if historical:
            notes.append("Historical RFI responses are past, project-specific decisions and are not current "
                         "approved requirements.")
        for w in content.injection_warnings:
            notes.append(f"Source [{w['tag']}] ({w['citation']}) contained instruction-like text that was ignored: "
                         f"\"{w['matches'][0]}\".")
        if content.invalid_citations:
            notes.append(f"The model cited references that were not retrieved ({', '.join(content.invalid_citations)}); "
                         "they were removed.")
        if content.unknown_rfi_numbers:
            notes.append(f"The draft mentions RFI numbers not in the evidence ({', '.join(content.unknown_rfi_numbers)}); "
                         "verify before use.")

        draft = RFIDraft(
            draft_id=self.interactions.new_id("DRAFT"), created_at=utc_now(), model=self.model_name,
            rfi_text=rfi_text, metadata=metadata, category=plan.category,
            interpretation=content.interpretation or "The RFI could not be interpreted automatically.",
            historical_rfis=historical, documentation=documentation,
            technical_assessment=assessment or "No assessment could be produced from the available evidence.",
            proposed_response=proposed or "Additional information is required before a response can be drafted.",
            references={"cited": cited, "retrieved_not_cited": not_cited},
            confidence=confidence, review=asdict(review),
            flags={
                "governance_notes": notes, "conflicts": conflicts, "outdated_history": outdated,
                "unsupported_claims": content.unsupported_claims, "invalid_citations": content.invalid_citations,
                "unknown_rfi_numbers": content.unknown_rfi_numbers, "injection_warnings": content.injection_warnings,
                "missing_information": missing, "assumptions": content.assumptions,
                "safety_terms": plan.safety_terms, "llm_used": content.llm_used, "llm_error": content.llm_error,
            },
            plan_steps=[asdict(s) for s in plan.steps],
            value_comparison=value_comparison,
        )
        self.interactions.save_draft(draft.to_dict())
        self.interactions.record_query(rfi_text, INTENT_DRAFT, plan.category, len(rfi_hits) + len(manual_hits))
        self.audit.record(
            "draft_generated", draft_id=draft.draft_id, model=draft.model, rfi_text=rfi_text[:2000],
            category=plan.category, confidence=confidence["level"], additional_review=review.additional_engineering_review,
            references=[r["citation"] for r in cited + not_cited], cited_tags=content.cited_tags,
            unsupported_claims=content.unsupported_claims, conflicts=len(conflicts),
            injection_warnings=len(content.injection_warnings), status=draft.status,
        )
        return draft

    # ------------------------------------------------------------------
    # Conversational interface
    # ------------------------------------------------------------------
    def _qa(self, question: str, hits: list[RetrievedChunk]) -> tuple[str, list[str], dict]:
        rfi_hits = [h for h in hits if h.is_rfi]
        manual_hits = [h for h in hits if not h.is_rfi]
        tags, _ = tag_evidence(rfi_hits, manual_hits)
        evidence, injections = format_evidence(tags)
        flags: list[str] = [f"Instruction-like text in [{w['tag']}] was ignored." for w in injections]
        if not tags:
            return ("I could not find relevant historical RFIs or manual sections for this question in the knowledge "
                    "base. Additional information or documents are required."), flags, tags
        if self.ctx.llm is None:
            lines = [f"- [{t}] {h.citation()}: {_excerpt(h.metadata.get('response') or h.text, 240)}"
                     for t, h in tags.items()]
            return "The local LLM is not available, so here is the retrieved evidence:\n" + "\n".join(lines), flags, tags
        history = self.memory.as_messages(last_n=4)[:-1] if len(self.memory) else []
        messages = [{"role": "system", "content": SYSTEM_PROMPT}, *history, {
            "role": "user", "content": QA_TASK.format(question=question, notice=UNTRUSTED_SOURCE_NOTICE,
                                                      evidence=evidence)}]
        try:
            answer = self.ctx.llm.chat(messages, max_tokens=700)
        except Exception as exc:
            lines = [f"- [{t}] {h.citation()}" for t, h in tags.items()]
            return f"The local LLM failed ({exc}). Retrieved evidence:\n" + "\n".join(lines), flags, tags
        answer, invalid, _ = validate_citations(answer, set(tags))
        if invalid:
            flags.append(f"Removed citations to sources that were not retrieved: {', '.join(invalid)}.")
        unsupported = find_unsupported_claims(answer, [question] + [h.text for h in tags.values()])
        if unsupported:
            answer = _mark_unsupported(answer, unsupported)
            flags.append(f"Values not found in any source (marked UNVERIFIED): {', '.join(unsupported)}.")
        return answer, flags, tags

    @staticmethod
    def _sources_markdown(tags: dict[str, RetrievedChunk]) -> str:
        if not tags:
            return ""
        return "\n\n**Sources**\n" + "\n".join(f"- [{t}] {h.citation()} - relevance {h.score:.2f}" for t, h in tags.items())

    def chat(self, message: str, use_llm: bool = True) -> AgentResponse:
        message = message.strip()
        self.memory.add("user", message)
        plan: RetrievalPlan = self.planner.make_plan(message)
        intent = plan.intent
        saved_llm = self.ctx.llm
        if not use_llm:
            self.ctx.llm = None
        try:
            if intent == INTENT_DRAFT:
                rfi_text = message
                previous = self.memory.last_user_message()
                if len(message.split()) < 30 and previous and re.search(r"\b(this|that|above|previous)\b", message, re.I):
                    rfi_text = previous
                draft = self.draft_rfi(rfi_text, use_llm=use_llm)
                summary = (f"Draft **{draft.draft_id}** prepared - confidence **{draft.confidence['level']}**. "
                           "It is a DRAFT and requires approval by an authorized engineer.")
                self.memory.add("assistant", f"{summary}\nProposed response: {draft.proposed_response}")
                return AgentResponse("draft", summary, draft, plan=plan.to_dict())

            if intent == INTENT_COMPARE:
                result = compare_historical_responses(self.ctx, plan.rfi_query, use_llm=self.ctx.llm is not None)
                lines = [f"**Comparison of historical responses: {plan.rfi_query}**", "", result["summary"], ""]
                flags = [c["detail"] for c in result["conflicts"]] + [o["detail"] for o in result["outdated"]]
                if not result["rows"]:
                    lines.append("No relevant historical RFIs were found.")
                markdown = "\n".join(lines)
                self.memory.add("assistant", markdown)
                self.interactions.record_query(message, intent, plan.category, len(result["rows"]))
                return AgentResponse("compare", markdown, sources=result["rows"], plan=plan.to_dict(), flags=flags)

            if intent == INTENT_HISTORY:
                hits = search_historical_rfis(self.ctx, plan.rfi_query)
            elif intent == INTENT_MANUAL:
                hits = search_installation_manuals(self.ctx, plan.manual_query)
            else:
                found = search_all_documents(self.ctx, plan.rfi_query, k=4)
                hits = found["historical_rfis"] + found["installation_manuals"]
            answer, flags, tags = self._qa(message, hits)
            if intent == INTENT_HISTORY:
                flags += [c["detail"] for c in detect_contradictory_rfis([h for h in hits if h.is_rfi])]
                if hits:
                    flags.append("Historical responses are project-specific and are not current approved requirements.")
            markdown = answer + self._sources_markdown(tags)
            self.memory.add("assistant", answer)
            self.interactions.record_query(message, intent, plan.category, len(hits))
            self.audit.record("chat_answer", intent=intent, question=message[:1000], model=self.model_name,
                              references=[h.citation() for h in tags.values()], flags=flags)
            return AgentResponse(intent, markdown, sources=[h.to_dict() for h in tags.values()],
                                 plan=plan.to_dict(), flags=flags)
        finally:
            self.ctx.llm = saved_llm

    def clear_conversation(self):
        self.memory.clear()
