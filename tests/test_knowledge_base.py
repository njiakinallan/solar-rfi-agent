from knowledge_base.vector_store import COLLECTION_MANUALS, COLLECTION_RFIS
from tools import (
    TOOL_REGISTRY,
    ToolContext,
    extract_rfi_metadata,
    identify_similar_rfis,
    retrieve_document_section,
    search_all_documents,
    search_historical_rfis,
    search_installation_manuals,
)


def ctx(services):
    return ToolContext(services.settings, services.retriever, None)


def test_collections_populated(services):
    assert services.store.count(COLLECTION_RFIS) == 34
    assert services.store.count(COLLECTION_MANUALS) > 50
    assert len(services.ingestion.list_documents(COLLECTION_MANUALS)) == 4


def test_tool_registry_complete():
    expected = {"search_historical_rfis", "search_installation_manuals", "search_all_documents",
                "retrieve_document_section", "identify_similar_rfis", "compare_historical_responses",
                "extract_rfi_metadata", "generate_rfi_draft", "evaluate_response_confidence",
                "flag_missing_information"}
    assert expected <= set(TOOL_REGISTRY)
    for spec in TOOL_REGISTRY.values():
        assert spec.description and spec.inputs and spec.output


def test_historical_rfi_search_ranks_relevant_first(services):
    hits = search_historical_rfis(ctx(services), "What torque for the bearing housing bolts?")
    assert hits[0].metadata["rfi_number"] == "SR-1005"
    filtered = search_historical_rfis(ctx(services), "pile", filters={"category": "Foundations & Piles"}, min_score=0)
    assert filtered and all(h.metadata["category"] == "Foundations & Piles" for h in filtered)


def test_similar_rfis_excludes_self(services):
    rows = identify_similar_rfis(ctx(services), "Piles are 3 degrees out of plumb", exclude_rfi_number="SR-1002")
    assert rows and all(r["rfi_number"] != "SR-1002" for r in rows)


def test_manual_search_prefers_latest_revision(services):
    hits = search_installation_manuals(ctx(services), "minimum clearance between torque tube and module frame")
    top = hits[0].metadata
    assert top["section_number"] == "4.3" and top["revision"] == "C" and top["page"] == 3
    assert "Rev C" in hits[0].citation() and "p. 3" in hits[0].citation()


def test_search_all_documents_merges(services):
    result = search_all_documents(ctx(services), "galvanizing repair zinc-rich paint")
    assert result["historical_rfis"] and result["installation_manuals"]
    assert result["merged"][0].score >= result["merged"][-1].score


def test_retrieve_document_section(services):
    hit = search_installation_manuals(ctx(services), "pre-drill hole diameter W6 piles")[0]
    section = retrieve_document_section(ctx(services), chunk_id=hit.id)
    assert section["found"] and section["section_number"] == "5" and "150 mm" in section["text"]


def test_extract_rfi_metadata():
    meta = extract_rfi_metadata("RFI No: X-12\nProject: Demo\nQuestion: Row 7 pile 12 is 4 degrees out of plumb. "
                                "Can we install the bearing?")
    assert meta["rfi_number"] == "X-12" and meta["project_name"] == "Demo"
    assert "4 degrees" in meta["measurements"] and "Row 7" in meta["locations"]
    assert meta["category"] == "Tolerances & Alignment"


def test_duplicate_detection_update_and_removal(services, tmp_path):
    source = services.settings.synthetic_dir / "ST-1_Fastener_Torque_Specification_RevD.txt"
    result = services.ingestion.ingest_file(source, COLLECTION_MANUALS)
    assert result.status == "duplicate"

    path = tmp_path / "extra_rfis.csv"
    path.write_text("RFI Number,Subject,Question,Response\nTMP-1,Temp test,Can we paint piles?,No.\n", encoding="utf-8")
    first = services.ingestion.ingest_file(path, COLLECTION_RFIS)
    assert first.status == "ingested" and first.records == 1
    item_id = f"rfi::{first.doc_id}::0"
    corrected = services.ingestion.update_rfi_record(item_id, {"category": "Corrosion & Coatings", "date": "2024-02-02"})
    assert corrected["manually_corrected"] and corrected["category"] == "Corrosion & Coatings"

    path.write_text("RFI Number,Subject,Question,Response\nTMP-1,Temp test,Can we paint piles?,No.\n"
                    "TMP-2,Temp 2,Can we weld?,No.\n", encoding="utf-8")
    updated = services.ingestion.ingest_file(path, COLLECTION_RFIS)
    assert updated.status == "ingested" and updated.records == 2
    assert first.doc_id not in {d["doc_id"] for d in services.ingestion.list_documents()}

    removed = services.ingestion.remove_document(updated.doc_id)
    assert removed == 2 and services.store.count(COLLECTION_RFIS) == 34


def test_reference_guided_retrieval_resolves_cited_sections(services):
    from tools.manual_search import sections_referenced_by_rfis

    hits = search_historical_rfis(ctx(services), "Can we drill holes in the torque tube for brackets?")
    referenced = sections_referenced_by_rfis(ctx(services), hits)
    top = referenced[0].metadata
    assert top["section_number"] == "2.1" and top["revision"] == "C" and top["referenced_by"] == "SR-1010"
    assert referenced[0].score < hits[0].score  # scaled down: indirect evidence
