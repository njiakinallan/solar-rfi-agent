"""Solar Construction RFI Assistant - Streamlit entry point.

Run with:  streamlit run app.py   (or scripts\\run_app.ps1)
"""
import streamlit as st

st.set_page_config(page_title="Solar RFI Assistant", page_icon=":material/solar_power:", layout="wide")

from interface import chat, dashboard, pages  # noqa: E402
from interface.components import apply_style, render_sidebar  # noqa: E402
from interface.state import get_services, init_session  # noqa: E402

get_services()
init_session()
apply_style()

navigation = st.navigation([
    st.Page(dashboard.render, title="Dashboard", icon=":material/dashboard:", url_path="dashboard", default=True),
    st.Page(chat.render, title="RFI Assistant", icon=":material/forum:", url_path="assistant"),
    st.Page(pages.rfi_explorer, title="Historical RFI Explorer", icon=":material/manage_search:", url_path="rfis"),
    st.Page(pages.technical_docs, title="Technical Documentation", icon=":material/menu_book:", url_path="manuals"),
    st.Page(pages.kb_management, title="Knowledge Base", icon=":material/database:", url_path="knowledge-base"),
    st.Page(pages.evaluation_feedback, title="Evaluation & Feedback", icon=":material/insights:", url_path="evaluation"),
])
render_sidebar()
navigation.run()
