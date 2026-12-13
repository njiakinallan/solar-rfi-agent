"""Document ingestion pipeline: read -> extract -> (correct) -> chunk -> embed -> store.

A JSON registry keeps track of every processed document (SHA-256 hash, collection,
metadata, chunk counts) so duplicates are detected and documents can be updated or
removed later.
"""
from __future__ import annotations

import hashlib
import json
import re
import threading
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from config.settings import Settings
from knowledge_base.document_processor import (
    MANUAL_FIELDS,
    RFI_FIELDS,
    ExtractedDocument,
    chunk_text,
    extract_document,
    extract_manual_metadata,
    extract_rfi_records,
)
from knowledge_base.vector_store import COLLECTION_MANUALS, COLLECTION_RFIS, VectorStore


@dataclass
class IngestionResult:
    status: str  # ingested | replaced | duplicate | error
    filename: str
    collection: str
    doc_id: str = ""
    chunks: int = 0
    records: int = 0
    message: str = ""
    warnings: list[str] = field(default_factory=list)


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def safe_filename(name: str) -> str:
    name = Path(name).name
    stem = re.sub(r"[^A-Za-z0-9._\- ]+", "_", Path(name).stem).strip(" .") or "document"
    return f"{stem}{Path(name).suffix.lower()}"


def rfi_document_text(record: dict) -> str:
    lines = [f"RFI {record.get('rfi_number', '')}: {record.get('subject', '')}"]
    for key, label in (("project_name", "Project"), ("contractor", "Contractor"), ("date", "Date"),
                       ("category", "Category"), ("question", "Question"), ("response", "Engineering response"),
                       ("references", "References"), ("additional_info", "Additional information")):
        if record.get(key):
            lines.append(f"{label}: {record[key]}")
    return "\n".join(lines)


def rfi_embedding_text(record: dict) -> str:
    return " ".join([
        record.get("subject", ""), record.get("question", ""), record.get("category", ""),
        "Response:", str(record.get("response", ""))[:500],
    ])


class DocumentRegistry:
    """Small JSON registry of processed documents (thread-safe within a process)."""

    def __init__(self, path: Path):
        self.path = path
        self._lock = threading.Lock()
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def load(self) -> dict[str, dict]:
        if not self.path.exists():
            return {}
        try:
            return json.loads(self.path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return {}

    def save(self, data: dict[str, dict]):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    def upsert(self, doc_id: str, entry: dict):
        with self._lock:
            data = self.load()
            data[doc_id] = entry
            self.save(data)

    def remove(self, doc_id: str) -> dict | None:
        with self._lock:
            data = self.load()
            entry = data.pop(doc_id, None)
            self.save(data)
            return entry

    def find_by_hash(self, sha: str) -> tuple[str, dict] | None:
        for doc_id, entry in self.load().items():
            if entry.get("sha256") == sha:
                return doc_id, entry
        return None

    def find_by_filename(self, filename: str, collection: str) -> tuple[str, dict] | None:
        for doc_id, entry in self.load().items():
            if entry.get("filename") == filename and entry.get("collection") == collection:
                return doc_id, entry
        return None


class IngestionService:
    def __init__(self, settings: Settings, store: VectorStore):
        self.settings = settings
        self.store = store
        self.registry = DocumentRegistry(settings.registry_path)

    # -- file handling --------------------------------------------------------
    def storage_dir(self, collection: str) -> Path:
        return self.settings.historical_rfis_dir if collection == COLLECTION_RFIS else self.settings.manuals_dir

    def save_upload(self, filename: str, data: bytes, collection: str) -> Path:
        target_dir = self.storage_dir(collection)
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / safe_filename(filename)
        target.write_bytes(data)
        return target

    # -- previews (allow manual correction before indexing) -------------------
    def preview_rfis(self, path: Path) -> tuple[ExtractedDocument, list[dict]]:
        doc = extract_document(path)
        return doc, extract_rfi_records(doc)

    def preview_manual(self, path: Path) -> tuple[ExtractedDocument, dict]:
        doc = extract_document(path)
        return doc, extract_manual_metadata(doc)

    def check_duplicate(self, path: Path) -> tuple[str, dict] | None:
        return self.registry.find_by_hash(file_sha256(path))

    # -- ingestion ------------------------------------------------------------
    def _prepare(self, path: Path, collection: str, replace: bool) -> tuple[str, str, IngestionResult | None]:
        sha = file_sha256(path)
        duplicate = self.registry.find_by_hash(sha)
        if duplicate and not replace:
            doc_id, entry = duplicate
            return sha, doc_id, IngestionResult(
                "duplicate", path.name, collection, doc_id,
                message=f"Identical content already indexed as '{entry.get('filename')}' "
                        f"({entry.get('collection')}). Use replace to re-index.",
            )
        # Same filename with new content -> treat as an update of that document.
        previous = self.registry.find_by_filename(path.name, collection) or duplicate
        if previous:
            self.remove_document(previous[0], delete_file=False)
        return sha, sha[:16], None

    def ingest_rfi_file(self, path: Path, records: list[dict] | None = None, replace: bool = False
                        ) -> IngestionResult:
        path = Path(path)
        try:
            sha, doc_id, early = self._prepare(path, COLLECTION_RFIS, replace)
            if early:
                return early
            if records is None:
                _, records = self.preview_rfis(path)
            records = [r for r in records if str(r.get("question", "")).strip() or str(r.get("response", "")).strip()]
            if not records:
                return IngestionResult("error", path.name, COLLECTION_RFIS,
                                       message="No RFI records with a question or response were found.")
            existing_numbers = {
                m["metadata"].get("rfi_number") for m in self.store.get(COLLECTION_RFIS)
            }
            warnings = []
            ids, docs, metas, embed_texts = [], [], [], []
            for i, record in enumerate(records):
                record = {k: ("" if v is None else v) for k, v in record.items()}
                if record.get("rfi_number") in existing_numbers:
                    warnings.append(f"RFI number {record['rfi_number']} already exists in another document")
                meta = {k: str(record.get(k, "")) for k in RFI_FIELDS}
                meta.update({
                    "doc_id": doc_id, "source": path.name, "record_index": i, "doc_type": "historical_rfi",
                    "additional_info": str(record.get("additional_info", "")),
                    "extraction_warnings": str(record.get("extraction_warnings", "")),
                })
                ids.append(f"rfi::{doc_id}::{i}")
                docs.append(rfi_document_text(record))
                metas.append(meta)
                embed_texts.append(rfi_embedding_text(record))
            self.store.add(COLLECTION_RFIS, ids, docs, metas, embed_texts)
            self.registry.upsert(doc_id, {
                "filename": path.name, "sha256": sha, "collection": COLLECTION_RFIS,
                "stored_path": str(path), "ingested_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "records": len(ids), "chunks": len(ids), "metadata": {},
            })
            return IngestionResult("ingested", path.name, COLLECTION_RFIS, doc_id, len(ids), len(ids),
                                   f"Indexed {len(ids)} historical RFI record(s).", warnings)
        except Exception as exc:
            return IngestionResult("error", path.name, COLLECTION_RFIS, message=str(exc))

    def ingest_manual_file(self, path: Path, metadata_overrides: dict | None = None, replace: bool = False
                           ) -> IngestionResult:
        path = Path(path)
        try:
            sha, doc_id, early = self._prepare(path, COLLECTION_MANUALS, replace)
            if early:
                return early
            doc, meta = self.preview_manual(path)
            meta.update({k: v for k, v in (metadata_overrides or {}).items() if k in MANUAL_FIELDS and v})
            ids, docs, metas = [], [], []
            for section in doc.sections:
                for piece in chunk_text(section.text, self.settings.chunk_size_words, self.settings.chunk_overlap_words):
                    index = len(ids)
                    ids.append(f"man::{doc_id}::{index}")
                    docs.append(piece)
                    metas.append({
                        **{k: meta.get(k, "") for k in MANUAL_FIELDS},
                        "doc_id": doc_id, "source": path.name, "doc_type": "installation_manual",
                        "section_number": section.section_number, "section_title": section.section_title,
                        "page": section.page if section.page is not None else "",
                        "chunk_index": index,
                    })
            if not ids:
                return IngestionResult("error", path.name, COLLECTION_MANUALS, message="No text found in document.")
            # Prefix the section heading so short chunks still embed with context.
            embed_texts = [
                f"{m['title']} {m['section_number']} {m['section_title']}. {d}" for d, m in zip(docs, metas)
            ]
            self.store.add(COLLECTION_MANUALS, ids, docs, metas, embed_texts)
            self.registry.upsert(doc_id, {
                "filename": path.name, "sha256": sha, "collection": COLLECTION_MANUALS,
                "stored_path": str(path), "ingested_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
                "records": 1, "chunks": len(ids), "pages": doc.page_count,
                "metadata": {k: meta.get(k, "") for k in MANUAL_FIELDS},
            })
            warnings = [meta["extraction_warnings"]] if meta.get("extraction_warnings") else []
            return IngestionResult("ingested", path.name, COLLECTION_MANUALS, doc_id, len(ids), 1,
                                   f"Indexed {len(ids)} chunk(s) from '{meta.get('title')}'.", warnings)
        except Exception as exc:
            return IngestionResult("error", path.name, COLLECTION_MANUALS, message=str(exc))

    def ingest_file(self, path: Path, collection: str, replace: bool = False) -> IngestionResult:
        if collection == COLLECTION_RFIS:
            return self.ingest_rfi_file(path, replace=replace)
        if collection == COLLECTION_MANUALS:
            return self.ingest_manual_file(path, replace=replace)
        raise ValueError(f"Unknown collection {collection!r}")

    def reindex_document(self, doc_id: str) -> IngestionResult:
        entry = self.registry.load().get(doc_id)
        if not entry:
            return IngestionResult("error", "", "", doc_id, message="Document not found in registry")
        path = Path(entry["stored_path"])
        if not path.exists():
            return IngestionResult("error", entry["filename"], entry["collection"], doc_id,
                                   message=f"Stored file is missing: {path}")
        if entry["collection"] == COLLECTION_MANUALS:
            return self.ingest_manual_file(path, entry.get("metadata"), replace=True)
        return self.ingest_rfi_file(path, replace=True)

    # -- management -----------------------------------------------------------
    def remove_document(self, doc_id: str, delete_file: bool = False) -> int:
        entry = self.registry.remove(doc_id)
        removed = sum(self.store.delete_where(c, {"doc_id": doc_id}) for c in (COLLECTION_RFIS, COLLECTION_MANUALS))
        if delete_file and entry and entry.get("stored_path"):
            stored = Path(entry["stored_path"])
            managed = (self.settings.historical_rfis_dir, self.settings.manuals_dir)
            if stored.exists() and any(stored.resolve().is_relative_to(d.resolve()) for d in managed):
                stored.unlink()
        return removed

    def list_documents(self, collection: str | None = None) -> list[dict]:
        rows = []
        for doc_id, entry in self.registry.load().items():
            if collection and entry.get("collection") != collection:
                continue
            rows.append({"doc_id": doc_id, **entry})
        return sorted(rows, key=lambda r: r.get("ingested_at", ""), reverse=True)

    def update_rfi_record(self, item_id: str, fields: dict) -> dict:
        """Manually correct an indexed RFI record (re-embeds the record)."""
        existing = self.store.get(COLLECTION_RFIS, ids=[item_id])
        if not existing:
            raise KeyError(f"RFI record {item_id} not found")
        meta = dict(existing[0]["metadata"])
        for key in RFI_FIELDS:
            if key in fields and fields[key] is not None:
                meta[key] = str(fields[key])
        meta["manually_corrected"] = True
        meta["extraction_warnings"] = ""
        self.store.update(COLLECTION_RFIS, item_id, rfi_document_text(meta), meta, rfi_embedding_text(meta))
        return meta

    def update_manual_metadata(self, doc_id: str, fields: dict) -> int:
        """Correct manual-level metadata (title, manufacturer, model, revision) on every chunk."""
        chunks = self.store.get(COLLECTION_MANUALS, where={"doc_id": doc_id})
        clean = {k: str(v) for k, v in fields.items() if k in MANUAL_FIELDS}
        for chunk in chunks:
            meta = {**chunk["metadata"], **clean, "manually_corrected": True}
            text = f"{meta['title']} {meta.get('section_number', '')} {meta.get('section_title', '')}. {chunk['document']}"
            self.store.update(COLLECTION_MANUALS, chunk["id"], chunk["document"], meta, text)
        entry = self.registry.load().get(doc_id)
        if entry:
            entry["metadata"] = {**entry.get("metadata", {}), **clean}
            self.registry.upsert(doc_id, entry)
        return len(chunks)


__all__ = ["IngestionService", "IngestionResult", "DocumentRegistry", "file_sha256", "asdict"]
