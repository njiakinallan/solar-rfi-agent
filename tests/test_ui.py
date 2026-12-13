"""Smoke tests: every Streamlit page renders without exceptions (LLM disabled for speed)."""
import pytest
from streamlit.testing.v1 import AppTest

PAGES = ["dashboard.render", "chat.render", "pages.rfi_explorer", "pages.technical_docs",
         "pages.kb_management", "pages.evaluation_feedback"]

SCRIPT = """
import streamlit as st
from interface import chat, dashboard, pages
from interface.components import render_sidebar
from interface.state import init_session
init_session()
st.session_state["use_llm"] = False
render_sidebar()
{call}()
"""


@pytest.fixture()
def isolated_env(services, monkeypatch):
    monkeypatch.setenv("SOLAR_RFI_DATA_DIR", str(services.settings.data_dir))
    monkeypatch.setenv("SOLAR_RFI_DATABASE_DIR", str(services.settings.database_dir))
    monkeypatch.setenv("SOLAR_RFI_LOGS_DIR", str(services.settings.logs_dir))
    from interface.state import get_services
    get_services.clear()
    yield
    get_services.clear()


@pytest.mark.parametrize("page", PAGES)
def test_page_renders(isolated_env, page):
    at = AppTest.from_string(SCRIPT.format(call=page), default_timeout=120).run()
    assert not at.exception, at.exception


def test_draft_form_generates_structured_draft(isolated_env):
    at = AppTest.from_string(SCRIPT.format(call="chat.draft_tab"), default_timeout=120).run()
    at.text_area[0].input("Piles in Block 4 Row 11 are 2.5 degrees out of plumb. Can the tracker be installed?")
    submit = next(b for b in at.button if b.label == "Generate draft response")
    submit.click().run()
    assert not at.exception, at.exception
    headings = [h.value for h in at.subheader]
    assert "E. Proposed Engineering Response (DRAFT)" in headings and "H. Engineering Review" in headings
