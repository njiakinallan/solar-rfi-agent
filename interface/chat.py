"""Page 2 - RFI Assistant (conversation + structured RFI draft generation)."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from interface.components import render_draft
from interface.state import build_agent, current_status

EXAMPLES = [
    "Have we previously answered an RFI concerning the minimum allowable clearance between the tracker torque "
    "tube and the module frame?",
    "Based on our installation manuals, what is the recommended installation procedure for the torque tube?",
    "Compare the historical responses concerning pile embedment requirements.",
    "Help me draft a response to this contractor's RFI: Piles in Block 4 Row 11 are 2.5 degrees out of plumb. "
    "Can the tracker be installed on these piles?",
]
SLOW_NOTE = "Running locally - generation on a CPU can take 1-2 minutes."


def _llm_notice():
    status = current_status()
    if not st.session_state["use_llm"]:
        st.info("Local LLM is switched off: answers are evidence summaries only.", icon=":material/info:")
    elif not status.connected:
        st.warning("Ollama is not running, so answers are evidence summaries only. Start it with `ollama serve`.",
                   icon=":material/warning:")
    elif not status.model_available:
        st.warning(f"Model `{st.session_state['model']}` is not installed (`ollama pull {st.session_state['model']}`).")


def _render_message(message: dict, index: int):
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        for flag in message.get("flags", []):
            st.warning(flag, icon=":material/gavel:")
        if message.get("sources") and message.get("kind") == "compare":
            df = pd.DataFrame(message["sources"])[["tag", "rfi_number", "date", "project", "decision",
                                                   "stated_values", "response"]]
            st.dataframe(df, hide_index=True, width="stretch")
        if message.get("plan"):
            with st.expander("Retrieval plan", icon=":material/account_tree:"):
                plan = message["plan"]
                st.markdown(f"**Intent:** {plan['intent'].replace('_', ' ')} · **Category:** {plan['category']}")
                for s in plan["steps"][:4]:
                    st.markdown(f"- {s['name']}: {s['detail']}")
        if message.get("draft"):
            with st.expander("Structured draft response", expanded=True, icon=":material/description:"):
                render_draft(message["draft"], key=f"chat{index}")


def _run_chat(prompt: str):
    st.session_state["chat_messages"].append({"role": "user", "content": prompt})
    agent = build_agent()
    with st.spinner(f"Searching the knowledge base and preparing an answer. {SLOW_NOTE}"):
        response = agent.chat(prompt, use_llm=agent.ctx.llm is not None)
    st.session_state["chat_messages"].append({
        "role": "assistant", "content": response.markdown, "kind": response.kind, "flags": response.flags,
        "sources": response.sources, "plan": response.plan,
        "draft": response.draft.to_dict() if response.draft else None,
    })


def chat_tab():
    _llm_notice()
    if not st.session_state["chat_messages"]:
        st.markdown("**Try an example:**")
        cols = st.columns(2)
        for i, example in enumerate(EXAMPLES):
            if cols[i % 2].button(example, key=f"ex{i}", width="stretch"):
                _run_chat(example)
                st.rerun()
    for i, message in enumerate(st.session_state["chat_messages"]):
        _render_message(message, i)
    prompt = st.chat_input("Ask about historical RFIs or manuals, or paste a contractor RFI to draft a response")
    if prompt:
        _run_chat(prompt)
        st.rerun()


def draft_tab():
    _llm_notice()
    st.caption("Paste a new contractor RFI. The agent retrieves similar historical RFIs and manual sections, then "
               "prepares a structured DRAFT for engineering review.")
    with st.form("draft_form"):
        c1, c2, c3, c4 = st.columns(4)
        rfi_number = c1.text_input("RFI number")
        project = c2.text_input("Project")
        contractor = c3.text_input("Contractor")
        model = c4.text_input("Tracker / product model")
        text = st.text_area("RFI question", height=180,
                            placeholder="e.g. In Block 9 Row 4 we measured 24 mm clearance between the torque tube "
                                        "and the module frame at maximum tilt. Is this acceptable?")
        submitted = st.form_submit_button("Generate draft response", icon=":material/auto_awesome:", type="primary")
    if submitted:
        if not text.strip():
            st.error("Enter the RFI question.")
        else:
            agent = build_agent()
            header = "\n".join(f"{label}: {value}" for label, value in (
                ("RFI No", rfi_number), ("Project", project), ("Contractor", contractor)) if value.strip())
            rfi_text = f"{header}\nQuestion: {text}" if header else text
            with st.spinner(f"Running the 12-step RFI workflow. {SLOW_NOTE}"):
                draft = agent.draft_rfi(rfi_text, metadata_overrides={"product_model": model},
                                        use_llm=agent.ctx.llm is not None)
            st.session_state["current_draft"] = draft.to_dict()
    if st.session_state.get("current_draft"):
        render_draft(st.session_state["current_draft"], key="form")


def render():
    st.title("RFI Assistant")
    chat, draft = st.tabs([":material/chat: Conversation", ":material/description: Draft RFI Response"])
    with chat:
        chat_tab()
    with draft:
        draft_tab()
