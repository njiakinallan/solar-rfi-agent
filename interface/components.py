"""Reusable Streamlit components: sidebar, status badges, draft viewer and review panel."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from agent.memory import FEEDBACK_TYPES
from interface.state import current_status, get_services
from tools.response_generator import RFIDraft

CONFIDENCE_ICON = {"HIGH": ":material/verified:", "MEDIUM": ":material/info:", "LOW": ":material/warning:"}

CSS = """
<style>
.block-container {padding-top: 2rem; max-width: 1300px;}
.draft-banner {border-left: 4px solid #b45309; background: rgba(180,83,9,0.08); padding: .6rem .9rem;
               border-radius: 4px; font-size: .9rem; margin-bottom: .8rem;}
.small-muted {color: #6b7280; font-size: .85rem;}
</style>
"""


def apply_style():
    st.markdown(CSS, unsafe_allow_html=True)


def render_sidebar():
    services = get_services()
    status = current_status()
    with st.sidebar:
        st.markdown("### :material/solar_power: Solar RFI Assistant")
        st.caption("Local AI - free and open source - no cloud inference")
        if status.connected:
            st.success(f"Ollama {status.version} connected", icon=":material/check_circle:")
        else:
            st.error("Ollama not reachable - run `ollama serve`", icon=":material/error:")

        with st.expander("Agent configuration", expanded=False, icon=":material/tune:"):
            models = status.models or [st.session_state["model"]]
            current = st.session_state["model"]
            options = models if current in models or f"{current}:latest" in models else [current, *models]
            index = next((i for i, m in enumerate(options) if m in (current, f"{current}:latest")), 0)
            st.session_state["model"] = st.selectbox("Local model", options, index=index,
                                                     help="Only locally installed Ollama models are listed.")
            if status.cloud_models_hidden:
                st.caption(f"{status.cloud_models_hidden} Ollama cloud model(s) hidden - cloud inference is not allowed.")
            st.session_state["temperature"] = st.slider("Temperature", 0.0, 1.0, float(st.session_state["temperature"]), 0.05)
            st.session_state["top_k_rfis"] = st.slider("Historical RFIs to retrieve", 1, 10, int(st.session_state["top_k_rfis"]))
            st.session_state["top_k_manuals"] = st.slider("Manual sections to retrieve", 1, 10,
                                                          int(st.session_state["top_k_manuals"]))
            st.session_state["use_llm"] = st.toggle("Use local LLM", value=st.session_state["use_llm"],
                                                    help="Off = evidence summaries only (fast, no generation).")
        if status.connected and not status.model_available:
            st.warning(f"Model `{st.session_state['model']}` is not installed. Run "
                       f"`ollama pull {st.session_state['model']}`.", icon=":material/download:")
        if st.button("Clear conversation", icon=":material/delete_sweep:", width="stretch"):
            st.session_state["memory"].clear()
            st.session_state["chat_messages"] = []
            st.toast("Conversation history cleared")
        st.divider()
        st.caption(f"Embeddings: `{services.settings.embedding_model.split('/')[-1]}` (local)")
        st.caption("All drafts require approval by an authorized engineer.")


def _draft_from(data) -> RFIDraft:
    return data if isinstance(data, RFIDraft) else RFIDraft(**data)


def render_draft(data, key: str):
    """Display a structured RFI draft (sections A-H) with the review / approval panel."""
    draft = _draft_from(data)
    services = get_services()
    status = services.interactions.draft_status(draft.draft_id)
    st.markdown(f"<div class='draft-banner'><b>{draft.disclaimer}</b></div>", unsafe_allow_html=True)

    level = draft.confidence["level"]
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Confidence", level, f"score {draft.confidence['score']}", delta_color="off")
    c2.metric("Category", draft.category)
    c3.metric("Engineering review", "Recommended" if draft.review["additional_engineering_review"] else "Standard")
    c4.metric("Status", "Approved" if status.startswith("APPROVED") else "Draft")

    st.subheader("A. RFI Interpretation")
    st.write(draft.interpretation)

    st.subheader("B. Relevant Historical RFIs")
    if draft.historical_rfis:
        for h in draft.historical_rfis:
            with st.expander(f"[{h['tag']}] RFI {h['rfi_number']} - {h['subject']}  ·  similarity {h['score']:.2f}"):
                st.caption(f"{h['project']} · {h['date']} · {h['category']}")
                st.markdown(f"**Question:** {h['question']}")
                st.markdown(f"**Historical response:** {h['response']}")
    else:
        st.info("No sufficiently similar historical RFIs were found.")

    st.subheader("C. Relevant Technical Documentation")
    if draft.documentation:
        df = pd.DataFrame([{
            "Tag": d["tag"], "Document": d["title"], "Rev": d["revision"], "Section": d["section_number"],
            "Title": d["section_title"], "Page": d["page"], "Relevance": d["score"],
            "Latest rev": "yes" if d["is_latest_revision"] else "older", "Source file": d["source"],
        } for d in draft.documentation])
        st.dataframe(df, hide_index=True, width="stretch")
        for d in draft.documentation:
            with st.expander(f"[{d['tag']}] excerpt - {d['title']} Rev {d['revision']} §{d['section_number']}"):
                st.write(d["excerpt"])
    else:
        st.info("No relevant installation manual sections were found.")

    st.subheader("D. Technical Assessment")
    st.write(draft.technical_assessment)
    if draft.value_comparison:
        st.caption("Values for reviewer comparison (RFI vs documentation - no automatic judgement)")
        st.dataframe(pd.DataFrame(draft.value_comparison)[["tag", "source", "rfi_values", "documented_values"]],
                     hide_index=True, width="stretch")
    for note in draft.flags.get("governance_notes", []):
        st.warning(note, icon=":material/gavel:")

    st.subheader("E. Proposed Engineering Response (DRAFT)")
    st.info(draft.proposed_response, icon=":material/edit_note:")
    if draft.flags.get("unsupported_claims"):
        st.error("Values not found in any source (marked UNVERIFIED): "
                 + ", ".join(draft.flags["unsupported_claims"]), icon=":material/report:")

    st.subheader("F. Supporting References")
    for ref in draft.references.get("cited", []):
        st.markdown(f"- **[{ref['tag']}]** {ref['citation']}")
    if not draft.references.get("cited"):
        st.caption("No references were cited in the proposed response.")
    if draft.references.get("retrieved_not_cited"):
        with st.expander("Retrieved but not cited"):
            for ref in draft.references["retrieved_not_cited"]:
                st.markdown(f"- [{ref['tag']}] {ref['citation']}")

    st.subheader("G. Confidence Classification")
    st.markdown(f"{CONFIDENCE_ICON.get(level, '')} **{level}** - score {draft.confidence['score']}/100")
    for r in draft.confidence.get("rationale", []):
        st.markdown(f"- {r}")

    st.subheader("H. Engineering Review")
    st.markdown("- Human approval required before release: **YES (always)**")
    st.markdown(f"- Additional engineering review recommended: "
                f"**{'YES' if draft.review['additional_engineering_review'] else 'NO'}**")
    for r in draft.review.get("reasons", []):
        st.markdown(f"  - {r}")
    if draft.flags.get("missing_information"):
        st.markdown("**Missing information**")
        for m in draft.flags["missing_information"]:
            st.markdown(f"- {m}")

    with st.expander("Agent workflow (12 steps)", icon=":material/account_tree:"):
        for s in draft.plan_steps:
            icon = {"done": "✅", "warning": "⚠️", "skipped": "⏭️"}.get(s["status"], "•")
            st.markdown(f"{icon} **{s['number']}. {s['name']}** - {s['detail']}")

    st.download_button("Download draft (Markdown)", draft.to_markdown(), file_name=f"{draft.draft_id}.md",
                       icon=":material/download:", key=f"dl_{key}")
    render_review_panel(draft, key)


def render_review_panel(draft: RFIDraft, key: str):
    services = get_services()
    store = services.interactions
    st.divider()
    st.markdown("#### Engineer review & feedback")
    st.caption("Feedback is stored locally for evaluation only. It never changes the knowledge base and is not "
               "treated as an approved engineering requirement.")
    c1, c2 = st.columns(2)
    if c1.button("Useful", icon=":material/thumb_up:", key=f"up_{key}", width="stretch"):
        store.add_feedback(draft.draft_id, "useful")
        st.toast("Feedback saved")
    if c2.button("Not useful", icon=":material/thumb_down:", key=f"down_{key}", width="stretch"):
        store.add_feedback(draft.draft_id, "not_useful")
        st.toast("Feedback saved")

    with st.form(f"feedback_{key}"):
        correction = st.text_area("Corrected response (optional)", value="", height=120)
        all_refs = draft.references.get("cited", []) + draft.references.get("retrieved_not_cited", [])
        wrong = st.multiselect("Incorrect document references", [f"[{r['tag']}] {r['citation']}" for r in all_refs])
        better = st.text_input("Better historical RFI match (RFI number)")
        comment = st.text_input("Comment")
        if st.form_submit_button("Submit feedback", icon=":material/send:"):
            saved = 0
            if correction.strip():
                store.add_feedback(draft.draft_id, "correction", correction); saved += 1
            for ref in wrong:
                store.add_feedback(draft.draft_id, "incorrect_reference", ref); saved += 1
            if better.strip():
                store.add_feedback(draft.draft_id, "better_match", better.strip()); saved += 1
            if comment.strip():
                store.add_feedback(draft.draft_id, "comment", comment); saved += 1
            services.audit.record("feedback", draft_id=draft.draft_id, items=saved)
            st.success(f"{saved} feedback item(s) saved." if saved else "Nothing to save.")

    with st.form(f"approve_{key}"):
        st.markdown("**Human approval** - required before this response can be considered final.")
        final_text = st.text_area("Final response text (edit as needed)", value=draft.proposed_response, height=160)
        reviewer = st.text_input("Reviewer name / credentials")
        comments = st.text_input("Approval comments")
        attest = st.checkbox("I am an authorized engineer. I have reviewed this draft and verified every reference, "
                             "value and assumption against the controlling project documents.")
        if st.form_submit_button("Approve draft", icon=":material/verified_user:", type="primary"):
            try:
                record = store.approve(draft.draft_id, reviewer, final_text, attest, comments)
                services.audit.record("draft_approved", draft_id=draft.draft_id, reviewer=record["reviewer"],
                                      references=[r["citation"] for r in draft.references.get("cited", [])])
                st.success(f"Approved by {record['reviewer']}. Saved to the local approvals log.")
            except ValueError as exc:
                st.error(str(exc))
