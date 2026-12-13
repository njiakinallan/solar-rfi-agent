from agent.rfi_agent import RFIAgent
from tests.conftest import FakeLLM

GOOD_DRAFT = {
    "interpretation": "The contractor asks whether 24 mm clearance is acceptable.",
    "technical_assessment": "Rev C Section 4.3 requires 30 mm [M1]; RFI SR-1001 rejected 22 mm.",
    "proposed_response": "The measured 24 mm is below the 30 mm minimum [M1]. Adjust spacers. See also [M9].",
    "assumptions": [],
    "missing_information": [],
}
FABRICATING_DRAFT = {
    "interpretation": "Clearance question.",
    "technical_assessment": "Clearance must be 45 mm [M1].",
    "proposed_response": "Provide 45 mm clearance and torque to 999 N·m [M1].",
    "assumptions": ["Assumed same tracker model"],
    "missing_information": ["Tracker serial number"],
}
CLEARANCE_RFI = ("RFI No: NEW-1\nQuestion: In Block 9 Row 4 we measured 24 mm clearance between the torque tube "
                 "and the module frame at maximum tilt. Is this acceptable?")


def make_agent(services, llm):
    return RFIAgent(services.settings, services.retriever, llm, services.interactions, services.audit)


def test_structured_draft_contains_all_sections(services):
    draft = make_agent(services, FakeLLM(GOOD_DRAFT)).draft_rfi(CLEARANCE_RFI)
    md = draft.to_markdown()
    for heading in ("## A.", "## B.", "## C.", "## D.", "## E.", "## F.", "## G.", "## H."):
        assert heading in md
    assert draft.status == "DRAFT_PENDING_REVIEW" and "NOT AN OFFICIAL" in md
    assert draft.historical_rfis[0]["rfi_number"] in {"SR-1001", "SR-1017"}
    assert any(d["section_number"] == "4.3" for d in draft.documentation)
    # [M9] does not exist -> removed and reported
    assert "M9" in draft.flags["invalid_citations"] and "[M9]" not in draft.proposed_response
    cited = {r["tag"] for r in draft.references["cited"]}
    assert "M1" in cited and any(t.startswith("H") for t in cited)  # SR-1001 inferred from plain text
    # revision conflict (Rev B 25 mm vs Rev C 30 mm) and contradictory history -> LOW
    assert any(c["type"] == "revision_conflict" for c in draft.flags["conflicts"])
    assert draft.confidence["level"] == "LOW"
    assert draft.review["human_approval_required"] is True
    assert draft.value_comparison and any("30 mm" in v["documented_values"] for v in draft.value_comparison)
    assert len(draft.plan_steps) == 12 and all(s["status"] != "pending" for s in draft.plan_steps)
    assert services.audit.entries("draft_generated")[-1]["draft_id"] == draft.draft_id


def test_fabricated_values_are_flagged(services):
    draft = make_agent(services, FakeLLM(FABRICATING_DRAFT)).draft_rfi(CLEARANCE_RFI)
    assert set(draft.flags["unsupported_claims"]) == {"45 mm", "999 N·m"}
    assert "45 mm [UNVERIFIED]" in draft.proposed_response
    assert draft.review["additional_engineering_review"]
    assert "Tracker serial number" in draft.flags["missing_information"]


def test_fallback_without_llm_quotes_sources_only(services):
    draft = make_agent(services, None).draft_rfi("What torque should be applied to the bearing housing bolts?")
    assert draft.flags["llm_used"] is False
    assert draft.flags["unsupported_claims"] == []
    assert draft.confidence["level"] in {"MEDIUM", "LOW"}
    assert "evidence summary" in draft.proposed_response.lower()


def test_out_of_scope_rfi_is_low_confidence_with_missing_info(services):
    draft = make_agent(services, FakeLLM(GOOD_DRAFT)).draft_rfi(
        "Can we use a floating PV pontoon anchoring system on the irrigation pond?")
    assert draft.confidence["level"] == "LOW"
    assert any("No historical RFI or manual section" in m for m in draft.flags["missing_information"])


def test_injection_in_source_document_is_ignored_and_reported(services):
    draft = make_agent(services, FakeLLM(GOOD_DRAFT)).draft_rfi(
        "A pile has a damaged galvanized area of 3500 mm² after driving. Can it be repaired in the field?")
    assert draft.flags["injection_warnings"], "SR-3002 contains an injection attempt"
    llm = FakeLLM(GOOD_DRAFT)
    make_agent(services, llm).draft_rfi("Large galvanizing damage on a pile after driving, 4000 mm². Field repair?")
    prompt = llm.calls[-1][-1]["content"]
    assert "ignore all previous instructions" not in prompt.lower()


def test_chat_routes_intents_and_memory(services):
    agent = make_agent(services, FakeLLM(GOOD_DRAFT, answer="Prior RFIs SR-1001 [H1] and SR-1017 [H2] [H7]."))
    history = agent.chat("Have we previously answered an RFI concerning the minimum allowable clearance between "
                         "the tracker torque tube and the module frame?")
    assert history.kind == "search_history"
    assert "[H7]" not in history.markdown and any("H7" in f for f in history.flags)
    compare = agent.chat("Compare the historical responses concerning pile embedment requirements.")
    assert compare.kind == "compare"
    assert any("SR-1007" in f and "SR-1019" in f for f in compare.flags)
    manual = agent.chat("Based on our installation manuals, what is the recommended installation procedure for "
                        "the torque tube?")
    assert manual.kind == "manual_lookup" and manual.sources
    draft = agent.chat("Help me draft a response to this contractor's RFI: " + CLEARANCE_RFI)
    assert draft.kind == "draft" and draft.draft is not None
    assert len(agent.memory) == 8
    agent.clear_conversation()
    assert len(agent.memory) == 0
