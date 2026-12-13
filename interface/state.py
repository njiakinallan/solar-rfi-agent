"""Streamlit resource caching and per-session agent construction."""
from __future__ import annotations

import streamlit as st

from agent.llm import OllamaClient, OllamaStatus
from agent.memory import ConversationMemory
from agent.rfi_agent import RFIAgent
from agent.services import Services, build_services
from knowledge_base.retrieval import Retriever


@st.cache_resource(show_spinner="Loading local embedding model and knowledge base ...")
def get_services() -> Services:
    return build_services()


@st.cache_data(ttl=15, show_spinner=False)
def ollama_status(host: str, model: str) -> OllamaStatus:
    return OllamaClient(host, model).status()


def init_session():
    defaults = {
        "chat_messages": [],
        "memory": ConversationMemory(),
        "model": get_services().settings.ollama_model,
        "temperature": get_services().settings.llm_temperature,
        "top_k_rfis": get_services().settings.top_k_rfis,
        "top_k_manuals": get_services().settings.top_k_manuals,
        "use_llm": True,
        "current_draft": None,
        "staged_uploads": {},
    }
    for key, value in defaults.items():
        st.session_state.setdefault(key, value)


def current_status() -> OllamaStatus:
    services = get_services()
    return ollama_status(services.settings.ollama_host, st.session_state["model"])


def build_agent() -> RFIAgent:
    services = get_services()
    settings = services.settings.with_overrides(
        ollama_model=st.session_state["model"], llm_temperature=float(st.session_state["temperature"]),
        top_k_rfis=int(st.session_state["top_k_rfis"]), top_k_manuals=int(st.session_state["top_k_manuals"]),
    )
    status = current_status()
    llm = None
    if st.session_state["use_llm"] and status.connected and status.model_available:
        llm = OllamaClient(settings.ollama_host, settings.ollama_model, settings.llm_temperature,
                           settings.llm_num_ctx, settings.llm_max_tokens, settings.llm_timeout_s)
    return RFIAgent(settings, Retriever(services.store, settings), llm, services.interactions, services.audit,
                    memory=st.session_state["memory"])
