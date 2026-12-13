from pathlib import Path

import pandas as pd
import pytest

from knowledge_base.document_processor import (
    DocumentProcessingError,
    chunk_text,
    extract_document,
    extract_manual_metadata,
    extract_rfi_records,
    map_columns,
    normalize_date,
)

SYN = Path(__file__).resolve().parent.parent / "data" / "synthetic_examples"
RFI_FILES = ["synthetic_rfi_log_2022_2025.xlsx", "synthetic_rfi_log_bluewater.csv",
             "synthetic_rfi_package_cedar_flats.docx", "synthetic_rfi_form_SR-4001.pdf"]


def _norm(value):
    return " ".join(str(value or "").lower().split())


def test_all_synthetic_rfis_extracted_with_correct_fields(ground_truth):
    extracted = {}
    for name in RFI_FILES:
        for record in extract_rfi_records(extract_document(SYN / name)):
            extracted[record["rfi_number"]] = record
    truth = {r["rfi_number"]: r for r in ground_truth["rfis"]}
    assert set(extracted) == set(truth)
    for number, expected in truth.items():
        got = extracted[number]
        for field in ("project_name", "subject", "date", "question", "response"):
            assert _norm(got[field]) == _norm(expected[field]), (number, field, got[field])
        if expected["category"]:
            assert got["category"] == expected["category"]


def test_manual_metadata_and_page_numbers(ground_truth):
    for manual in ground_truth["manuals"]:
        doc = extract_document(SYN / manual["source"])
        meta = extract_manual_metadata(doc)
        for field in ("title", "manufacturer", "product_model", "revision", "document_date"):
            assert meta[field] == manual[field], (manual["source"], field, meta[field])
        for section, page in manual["section_pages"].items():
            found = [s for s in doc.sections if s.section_number == section]
            assert found and found[0].page == page, (manual["source"], section)


def test_docx_page_breaks_tracked():
    doc = extract_document(SYN / "ST-1_Foundation_Installation_Guide_RevA.docx")
    pages = {s.section_number: s.page for s in doc.sections}
    assert pages["1"] == 1 and pages["3"] == 2 and pages["5"] == 3


def test_column_alias_mapping_handles_different_layouts():
    mapping = map_columns(["RFI #", "Job", "GC", "Title", "Request", "Reply", "Submitted", "Spec Section"])
    assert mapping == {"rfi_number": "RFI #", "project_name": "Job", "contractor": "GC", "subject": "Title",
                       "question": "Request", "response": "Reply", "date": "Submitted", "references": "Spec Section"}


def test_unlabelled_text_becomes_single_record_with_warnings(tmp_path):
    path = tmp_path / "loose_rfi.txt"
    path.write_text("The contractor asks whether the damper can be installed before torquing.", encoding="utf-8")
    records = extract_rfi_records(extract_document(path))
    assert len(records) == 1
    assert "missing engineering response" in records[0]["extraction_warnings"]
    assert records[0]["rfi_number"] == "loose_rfi-1"


def test_table_without_question_columns_is_ignored(tmp_path):
    path = tmp_path / "other.csv"
    pd.DataFrame({"Name": ["a"], "Value": ["b"]}).to_csv(path, index=False)
    assert extract_rfi_records(extract_document(path)) == []


def test_chunking_respects_size_and_overlap():
    text = " ".join(f"Sentence number {i} about torque tube splices." for i in range(200))
    chunks = chunk_text(text, size_words=50, overlap_words=10)
    assert len(chunks) > 5
    assert all(len(c.split()) <= 60 for c in chunks)
    assert chunks[1].split()[:10] == chunks[0].split()[-10:]


def test_date_normalisation():
    assert normalize_date("05/06/2024") == "2024-05-06"
    assert normalize_date("2024-01-10") == "2024-01-10"
    assert normalize_date("") == ""
    assert normalize_date("sometime in spring") == "sometime in spring"


def test_unsupported_file_type_rejected(tmp_path):
    path = tmp_path / "image.png"
    path.write_bytes(b"\x89PNG")
    with pytest.raises(DocumentProcessingError):
        extract_document(path)
