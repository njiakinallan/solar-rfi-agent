"""Page 1 - Dashboard."""
from __future__ import annotations

import pandas as pd
import streamlit as st

from interface.state import current_status, get_services
from knowledge_base.vector_store import COLLECTION_MANUALS, COLLECTION_RFIS


def load_demo(services):
    from scripts.load_demo_data import load_demo_data

    with st.spinner("Indexing synthetic demonstration documents ..."):
        results = load_demo_data(services)
    for r in results:
        (st.success if r.status == "ingested" else st.info)(f"{r.filename}: {r.message}")


def render():
    services = get_services()
    st.title("Dashboard")
    st.caption("Solar construction RFI knowledge assistant - running entirely on this computer.")

    docs = services.ingestion.list_documents()
    manuals = [d for d in docs if d["collection"] == COLLECTION_MANUALS]
    rfi_count = services.store.count(COLLECTION_RFIS)
    drafts = services.interactions.drafts.read()
    status = current_status()

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Historical RFIs indexed", rfi_count)
    c2.metric("Installation manuals indexed", len(manuals))
    c3.metric("Documents processed", len(docs))
    c4.metric("Draft responses generated", len(drafts))
    c5.metric("Ollama", "Connected" if status.connected else "Offline",
              f"{st.session_state['model']}" + ("" if status.model_available else " (not installed)"),
              delta_color="off")

    if not docs:
        st.info("The knowledge base is empty. Upload documents on the **Knowledge Base** page, or load the "
                "synthetic demonstration data set.", icon=":material/info:")
        if st.button("Load synthetic demo data", icon=":material/dataset:", type="primary"):
            load_demo(services)
            st.rerun()

    left, right = st.columns([3, 2])
    with left:
        st.subheader("Knowledge base status")
        if docs:
            df = pd.DataFrame([{
                "Document": d["filename"],
                "Collection": "Historical RFIs" if d["collection"] == COLLECTION_RFIS else "Manuals",
                "Revision": d.get("metadata", {}).get("revision", ""),
                "Records": d.get("records", 0), "Chunks": d.get("chunks", 0),
                "Indexed (UTC)": d.get("ingested_at", "")[:16].replace("T", " "),
            } for d in docs])
            st.dataframe(df, hide_index=True, width="stretch")
            st.caption(f"Manual chunks in vector store: {services.store.count(COLLECTION_MANUALS)} · "
                       f"Vector store: local ChromaDB at `{services.settings.chroma_dir}`")
        else:
            st.caption("No documents indexed yet.")

        if rfi_count:
            st.subheader("Historical RFIs by technical category")
            rows = services.store.get(COLLECTION_RFIS)
            counts = pd.Series([r["metadata"].get("category", "General") for r in rows]).value_counts()
            chart = counts.rename_axis("Category").reset_index(name="RFIs").sort_values("RFIs")
            st.bar_chart(chart, x="Category", y="RFIs", horizontal=True, color="#2563eb", height=320)

    with right:
        st.subheader("Recent queries")
        recent = services.interactions.recent_queries(10)
        if recent:
            st.dataframe(pd.DataFrame([{
                "Time (UTC)": q["timestamp"][11:16], "Query": q["query"][:80],
                "Intent": q["intent"].replace("_", " "), "Results": q["results"],
            } for q in recent]), hide_index=True, width="stretch")
        else:
            st.caption("No queries yet - try the RFI Assistant.")

        st.subheader("System status")
        st.markdown(f"- **Local LLM:** {'✅' if status.connected else '❌'} Ollama {status.version or ''} at "
                    f"`{services.settings.ollama_host}`")
        st.markdown(f"- **Model:** `{st.session_state['model']}` "
                    f"{'✅ installed' if status.model_available else '❌ not installed'}")
        if status.models:
            st.markdown(f"- **Local models available:** {', '.join(status.models)}")
        st.markdown(f"- **Embeddings:** `{services.settings.embedding_model}` (CPU, local)")
        st.markdown("- **Cloud / paid services:** none used")
        if status.error:
            st.error(status.error)
