"""Pages 3-6: Historical RFI Explorer, Technical Documentation, Knowledge Base Management,
Evaluation & Feedback."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import streamlit as st

from config.settings import PROJECT_ROOT
from interface.state import get_services
from knowledge_base.document_processor import MANUAL_FIELDS, RFI_FIELDS, SUPPORTED_EXTENSIONS
from knowledge_base.vector_store import COLLECTION_MANUALS, COLLECTION_RFIS
from tools import ToolContext, identify_similar_rfis, retrieve_document_section, search_installation_manuals

EVAL_RESULTS = PROJECT_ROOT / "documentation" / "evaluation_results.json"


def _ctx() -> ToolContext:
    services = get_services()
    return ToolContext(services.settings, services.retriever, None)


# ---------------------------------------------------------------------------
# Page 3 - Historical RFI Explorer
# ---------------------------------------------------------------------------

def rfi_explorer():
    services = get_services()
    st.title("Historical RFI Explorer")
    rows = services.store.get(COLLECTION_RFIS)
    if not rows:
        st.info("No historical RFIs are indexed yet. Add RFI logs on the Knowledge Base page.")
        return
    df = pd.DataFrame([{"id": r["id"], **{k: r["metadata"].get(k, "") for k in RFI_FIELDS},
                        "source": r["metadata"].get("source", ""),
                        "warnings": r["metadata"].get("extraction_warnings", "")} for r in rows])

    query = st.text_input("Semantic search", placeholder="e.g. pile refusal before design embedment",
                          help="Ranks RFIs by meaning (local embeddings) plus keyword overlap.")
    f1, f2, f3, f4 = st.columns(4)
    categories = f1.multiselect("Category", sorted(df["category"].unique()))
    projects = f2.multiselect("Project", sorted(p for p in df["project_name"].unique() if p))
    contractors = f3.multiselect("Contractor", sorted(c for c in df["contractor"].unique() if c))
    sources = f4.multiselect("Source document", sorted(df["source"].unique()))
    dates = pd.to_datetime(df["date"], errors="coerce")
    if dates.notna().any():
        lo, hi = dates.min().date(), dates.max().date()
        date_range = st.slider("Date range", min_value=lo, max_value=hi, value=(lo, hi)) if lo < hi else (lo, hi)
        mask_dates = dates.isna() | ((dates.dt.date >= date_range[0]) & (dates.dt.date <= date_range[1]))
    else:
        mask_dates = pd.Series(True, index=df.index)

    view = df[mask_dates]
    for column, selected in (("category", categories), ("project_name", projects),
                             ("contractor", contractors), ("source", sources)):
        if selected:
            view = view[view[column].isin(selected)]
    if query.strip():
        hits = services.retriever.search_rfis(query, k=50, min_score=0.25)
        scores = {h.id: round(h.score, 3) for h in hits}
        view = view[view["id"].isin(scores)].assign(relevance=lambda d: d["id"].map(scores))
        view = view.sort_values("relevance", ascending=False)
    else:
        view = view.sort_values("date", ascending=False)

    st.caption(f"{len(view)} of {len(df)} RFIs")
    columns = ["rfi_number", "date", "project_name", "subject", "category"] + (["relevance"] if query.strip() else [])
    event = st.dataframe(view[columns], hide_index=True, width="stretch", on_select="rerun",
                         selection_mode="single-row", key="rfi_table")
    selected_rows = event.selection.rows if event and event.selection else []
    if not selected_rows:
        st.caption("Select a row to see details, similar RFIs, or correct its metadata.")
        return
    record = view.iloc[selected_rows[0]].to_dict()
    st.divider()
    st.subheader(f"RFI {record['rfi_number']} - {record['subject']}")
    st.caption(f"{record['project_name']} · {record['contractor']} · {record['date']} · {record['category']} · "
               f"source: {record['source']}")
    st.markdown(f"**Question:** {record['question']}")
    st.markdown(f"**Engineering response:** {record['response']}")
    if record["references"]:
        st.markdown(f"**References:** {record['references']}")
    if record["warnings"]:
        st.warning(f"Extraction warnings: {record['warnings']}")
    st.caption("Historical responses are past, project-specific decisions - not current approved requirements.")

    left, right = st.columns(2)
    with left:
        st.markdown("**Similar historical RFIs**")
        similar = identify_similar_rfis(_ctx(), f"{record['subject']} {record['question']}", k=5,
                                        exclude_rfi_number=record["rfi_number"])
        if similar:
            st.dataframe(pd.DataFrame(similar)[["rfi_number", "subject", "date", "similarity"]],
                         hide_index=True, width="stretch")
        else:
            st.caption("None above the relevance threshold.")
    with right:
        with st.form("correct_rfi"):
            st.markdown("**Correct extracted metadata**")
            edits = {f: st.text_input(f.replace("_", " ").title(), value=str(record.get(f, "")))
                     for f in ("rfi_number", "project_name", "contractor", "subject", "category", "date", "references")}
            edits["question"] = st.text_area("Question", value=record["question"])
            edits["response"] = st.text_area("Response", value=record["response"])
            if st.form_submit_button("Save correction", icon=":material/save:"):
                services.ingestion.update_rfi_record(record["id"], edits)
                services.audit.record("rfi_metadata_corrected", item_id=record["id"], rfi_number=edits["rfi_number"])
                st.success("Record updated and re-embedded.")
                st.rerun()


# ---------------------------------------------------------------------------
# Page 4 - Technical Documentation
# ---------------------------------------------------------------------------

def technical_docs():
    services = get_services()
    st.title("Technical Documentation")
    manuals = services.ingestion.list_documents(COLLECTION_MANUALS)
    if not manuals:
        st.info("No installation manuals are indexed yet. Add them on the Knowledge Base page.")
        return
    table = pd.DataFrame([{"doc_id": m["doc_id"], "Title": m["metadata"].get("title", ""),
                           "Manufacturer": m["metadata"].get("manufacturer", ""),
                           "Product / model": m["metadata"].get("product_model", ""),
                           "Revision": m["metadata"].get("revision", ""),
                           "Date": m["metadata"].get("document_date", ""), "Pages": m.get("pages") or "",
                           "Chunks": m.get("chunks", 0), "File": m["filename"]} for m in manuals])

    search_tab, browse_tab = st.tabs([":material/search: Search sections", ":material/menu_book: Browse documents"])
    with search_tab:
        query = st.text_input("Search installation manuals",
                              placeholder="e.g. splice distance from bearing centerline")
        c1, c2, c3 = st.columns(3)
        manufacturer = c1.selectbox("Manufacturer", ["All"] + sorted(table["Manufacturer"].unique()))
        model = c2.selectbox("Product / model", ["All"] + sorted(table["Product / model"].unique()))
        revision = c3.selectbox("Revision", ["All"] + sorted(table["Revision"].unique()))
        filters = {k: v for k, v in (("manufacturer", manufacturer), ("product_model", model),
                                     ("revision", revision)) if v != "All"}
        if query.strip():
            hits = search_installation_manuals(_ctx(), query, k=8, filters=filters, min_score=0.25)
            if not hits:
                st.info("No matching sections.")
            for i, hit in enumerate(hits):
                m = hit.metadata
                with st.expander(f"{m.get('title')} · Rev {m.get('revision')} · §{m.get('section_number') or '-'} "
                                 f"{m.get('section_title', '')} · p. {m.get('page') or 'n/a'} · relevance {hit.score:.2f}",
                                 expanded=i == 0):
                    st.write(hit.text)
                    st.caption(hit.citation())
                    if st.button("Show full section", key=f"sec_{hit.id}"):
                        section = retrieve_document_section(_ctx(), chunk_id=hit.id)
                        st.markdown(f"**{section['citation']}**")
                        st.text(section["text"])
    with browse_tab:
        st.dataframe(table.drop(columns=["doc_id"]), hide_index=True, width="stretch")
        choice = st.selectbox("Document", table.index, format_func=lambda i: f"{table.loc[i, 'Title']} "
                              f"(Rev {table.loc[i, 'Revision']}, {table.loc[i, 'File']})")
        doc_id = table.loc[choice, "doc_id"]
        chunks = services.store.get(COLLECTION_MANUALS, where={"doc_id": doc_id})
        sections = sorted({(c["metadata"].get("section_number", ""), c["metadata"].get("section_title", ""))
                           for c in chunks}, key=lambda s: [int(p) if p.isdigit() else 0 for p in s[0].split(".")] if s[0] else [-1])
        labels = [f"{n} {t}".strip() or "(front matter)" for n, t in sections]
        pick = st.selectbox("Section", range(len(sections)), format_func=lambda i: labels[i])
        number = sections[pick][0]
        if number:
            section = retrieve_document_section(_ctx(), doc_id=doc_id, section_number=number)
        else:
            first = next(c for c in chunks if not c["metadata"].get("section_number"))
            section = retrieve_document_section(_ctx(), chunk_id=first["id"])
        if section.get("found"):
            st.markdown(f"**{section['citation']}** - pages {', '.join(map(str, section['pages'])) or 'n/a'}")
            st.text(section["text"])


# ---------------------------------------------------------------------------
# Page 5 - Knowledge Base Management
# ---------------------------------------------------------------------------

def _stage_uploads(files, collection) -> list[Path]:
    services = get_services()
    staged = st.session_state["staged_uploads"]
    paths = []
    for f in files:
        key = f"{collection}:{f.file_id}"
        if key not in staged:
            staged[key] = str(services.ingestion.save_upload(f.name, f.getvalue(), collection))
        paths.append(Path(staged[key]))
    return paths


def kb_management():
    services = get_services()
    st.title("Knowledge Base Management")
    st.warning("Uploaded documents stay on this computer (data/ and database/ are excluded from Git). Treat their "
               "content as untrusted reference material.", icon=":material/lock:")

    upload_tab, manage_tab, maintenance_tab = st.tabs([":material/upload_file: Upload & process",
                                                       ":material/folder_managed: Manage documents",
                                                       ":material/build: Maintenance"])
    with upload_tab:
        collection = st.radio("Collection", [COLLECTION_RFIS, COLLECTION_MANUALS], horizontal=True,
                              format_func=lambda c: "Historical RFIs" if c == COLLECTION_RFIS else "Installation manuals")
        files = st.file_uploader("Upload documents", type=[e.lstrip(".") for e in sorted(SUPPORTED_EXTENSIONS)],
                                 accept_multiple_files=True, key=f"uploader_{collection}")
        for path in _stage_uploads(files or [], collection):
            with st.container(border=True):
                st.markdown(f"**{path.name}**")
                duplicate = services.ingestion.check_duplicate(path)
                replace = False
                if duplicate:
                    st.info(f"Identical content is already indexed as '{duplicate[1]['filename']}'.")
                    replace = st.checkbox("Re-index anyway (replace)", key=f"rep_{path}")
                try:
                    if collection == COLLECTION_RFIS:
                        _, records = services.ingestion.preview_rfis(path)
                        if not records:
                            st.error("No RFI records could be extracted from this file.")
                            continue
                        st.caption(f"{len(records)} record(s) extracted. Review and correct before indexing.")
                        columns = RFI_FIELDS + ["extraction_warnings"]
                        edited = st.data_editor(pd.DataFrame(records)[columns], key=f"ed_{path}",
                                                num_rows="dynamic", width="stretch")
                        if st.button("Index RFIs", key=f"idx_{path}", type="primary", icon=":material/database:"):
                            result = services.ingestion.ingest_rfi_file(
                                path, records=edited.fillna("").to_dict("records"), replace=replace)
                            _report(result)
                    else:
                        doc, meta = services.ingestion.preview_manual(path)
                        st.caption(f"{len(doc.sections)} section(s) found"
                                   + (f", {doc.page_count} page(s)" if doc.page_count else "")
                                   + ". Review and correct the document metadata.")
                        cols = st.columns(len(MANUAL_FIELDS))
                        overrides = {f: cols[i].text_input(f.replace("_", " ").title(), meta.get(f, ""),
                                                           key=f"m_{f}_{path}")
                                     for i, f in enumerate(MANUAL_FIELDS)}
                        if meta.get("extraction_warnings"):
                            st.caption(f"Extraction warnings: {meta['extraction_warnings']}")
                        if st.button("Index manual", key=f"idx_{path}", type="primary", icon=":material/database:"):
                            _report(services.ingestion.ingest_manual_file(path, overrides, replace=replace))
                except Exception as exc:
                    st.error(f"Could not process {path.name}: {exc}")

    with manage_tab:
        docs = services.ingestion.list_documents()
        if not docs:
            st.caption("No documents indexed.")
        else:
            st.dataframe(pd.DataFrame([{
                "File": d["filename"], "Collection": d["collection"], "Records": d.get("records"),
                "Chunks": d.get("chunks"), "Revision": d.get("metadata", {}).get("revision", ""),
                "Indexed (UTC)": d.get("ingested_at", ""), "doc_id": d["doc_id"]} for d in docs]),
                hide_index=True, width="stretch")
            names = {d["doc_id"]: f"{d['filename']} ({d['collection']})" for d in docs}
            doc_id = st.selectbox("Select document", list(names), format_func=names.get)
            entry = next(d for d in docs if d["doc_id"] == doc_id)
            c1, c2, c3 = st.columns(3)
            if c1.button("Re-process / update", icon=":material/sync:", width="stretch"):
                _report(services.ingestion.reindex_document(doc_id))
            delete_file = c3.checkbox("Also delete the uploaded file")
            if c2.button("Remove from knowledge base", icon=":material/delete:", width="stretch"):
                removed = services.ingestion.remove_document(doc_id, delete_file=delete_file)
                services.audit.record("document_removed", doc_id=doc_id, filename=entry["filename"], chunks=removed)
                st.success(f"Removed {removed} entries.")
                st.rerun()
            if entry["collection"] == COLLECTION_MANUALS:
                with st.form("manual_meta"):
                    st.markdown("**Correct manual metadata**")
                    cols = st.columns(len(MANUAL_FIELDS))
                    fields = {f: cols[i].text_input(f.replace("_", " ").title(), entry.get("metadata", {}).get(f, ""))
                              for i, f in enumerate(MANUAL_FIELDS)}
                    if st.form_submit_button("Save metadata"):
                        n = services.ingestion.update_manual_metadata(doc_id, fields)
                        st.success(f"Updated {n} chunk(s).")

    with maintenance_tab:
        if st.button("Load synthetic demo data", icon=":material/dataset:"):
            from interface.dashboard import load_demo
            load_demo(services)
        if st.button("Back up database and logs", icon=":material/backup:"):
            from scripts.backup_database import backup
            st.success(f"Backup written to {backup(services.settings)}")
        st.divider()
        confirm = st.checkbox("I understand this deletes every indexed document from the vector store")
        if st.button("Reset knowledge base", icon=":material/restart_alt:", disabled=not confirm):
            services.store.reset()
            services.ingestion.registry.save({})
            services.audit.record("knowledge_base_reset")
            st.success("Knowledge base cleared.")


def _report(result):
    if result.status in ("ingested", "replaced"):
        st.success(f"{result.filename}: {result.message}")
        get_services().audit.record("document_ingested", filename=result.filename, collection=result.collection,
                                    doc_id=result.doc_id, chunks=result.chunks)
    elif result.status == "duplicate":
        st.info(result.message)
    else:
        st.error(f"{result.filename}: {result.message}")
    for w in result.warnings:
        st.caption(f"⚠ {w}")


# ---------------------------------------------------------------------------
# Page 6 - Evaluation & Feedback
# ---------------------------------------------------------------------------

def evaluation_feedback():
    services = get_services()
    st.title("Evaluation & Feedback")
    drafts = services.interactions.drafts.read()
    feedback = services.interactions.feedback.read()
    approvals = services.interactions.approvals.read()
    useful = sum(f["type"] == "useful" for f in feedback)
    not_useful = sum(f["type"] == "not_useful" for f in feedback)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Drafts generated", len(drafts))
    c2.metric("Approved by engineers", len(approvals))
    c3.metric("Rated useful", f"{useful / (useful + not_useful):.0%}" if useful + not_useful else "-",
              f"{useful + not_useful} rating(s)", delta_color="off")
    c4.metric("Feedback items", len(feedback))

    perf_tab, fb_tab, eval_tab, audit_tab = st.tabs([":material/monitoring: Agent performance",
                                                     ":material/reviews: User feedback",
                                                     ":material/science: Retrieval quality",
                                                     ":material/receipt_long: Audit log"])
    with perf_tab:
        if drafts:
            ddf = pd.DataFrame([{"Confidence": d["confidence"]["level"], "Category": d.get("category", ""),
                                 "Review": d["review"]["additional_engineering_review"],
                                 "Unsupported values": len(d["flags"].get("unsupported_claims", [])),
                                 "LLM used": d["flags"].get("llm_used", False)} for d in drafts])
            left, right = st.columns(2)
            with left:
                st.markdown("**Drafts by confidence level**")
                counts = ddf["Confidence"].value_counts().reindex(["HIGH", "MEDIUM", "LOW"], fill_value=0)
                st.bar_chart(counts.rename_axis("Confidence").reset_index(name="Drafts"), x="Confidence",
                             y="Drafts", color="#2563eb", height=260)
            with right:
                st.markdown("**Governance indicators**")
                st.metric("Drafts needing additional engineering review", f"{ddf['Review'].mean():.0%}")
                st.metric("Drafts with unsupported values flagged", f"{(ddf['Unsupported values'] > 0).mean():.0%}")
                st.metric("Drafts generated with the local LLM", f"{ddf['LLM used'].mean():.0%}")
        else:
            st.caption("No drafts generated yet.")
    with fb_tab:
        if feedback:
            fdf = pd.DataFrame(feedback)
            st.dataframe(fdf[["timestamp", "draft_id", "type", "value", "reviewer"]].iloc[::-1],
                         hide_index=True, width="stretch")
            st.caption("Corrections and suggested matches are recorded for review; they do not modify the knowledge "
                       "base or become approved requirements.")
        else:
            st.caption("No feedback recorded yet.")
        if approvals:
            st.markdown("**Approved responses**")
            st.dataframe(pd.DataFrame(approvals)[["timestamp", "draft_id", "reviewer", "final_text"]].iloc[::-1],
                         hide_index=True, width="stretch")
    with eval_tab:
        st.caption("Evaluation against the synthetic test set (data/synthetic_examples/eval_cases.json).")
        if st.button("Run retrieval & governance evaluation (no LLM, ~30 s)", icon=":material/play_arrow:"):
            from scripts.run_evaluation import run_evaluation
            with st.spinner("Running evaluation on a temporary copy of the synthetic knowledge base ..."):
                st.session_state["eval_live"] = run_evaluation(use_llm=False)
        results = st.session_state.get("eval_live")
        if results is None and EVAL_RESULTS.exists():
            results = json.loads(EVAL_RESULTS.read_text(encoding="utf-8"))
            st.caption(f"Showing saved results from {results.get('generated_at', '?')} "
                       f"(LLM: {results.get('llm_model') or 'not used'}).")
        if results:
            summary = results["summary"]
            st.dataframe(pd.DataFrame([{"Metric": k.replace("_", " "), "Value": v} for k, v in summary.items()]),
                         hide_index=True, width="stretch")
            st.dataframe(pd.DataFrame(results["cases"]).drop(columns=["proposed_response"], errors="ignore"),
                         hide_index=True, width="stretch")
    with audit_tab:
        entries = services.audit.entries()
        if entries:
            st.dataframe(pd.DataFrame(entries[-200:][::-1]).astype(str), hide_index=True, width="stretch")
        else:
            st.caption("The audit log is empty.")
