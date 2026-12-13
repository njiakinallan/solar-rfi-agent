"""Text and metadata extraction for PDF, DOCX, TXT, CSV and Excel documents.

The extraction is deliberately tolerant: historical RFI logs come in many layouts, so
both tabular files (column-name aliases) and free-text documents (labelled fields such
as ``Question:`` / ``Response:``) are supported. Every extracted record carries a list
of ``extraction_warnings`` so that a user can correct it before indexing.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import pandas as pd

from knowledge_base.taxonomy import classify

SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md", ".csv", ".xlsx", ".xls"}

RFI_FIELDS = [
    "rfi_number", "project_name", "contractor", "subject", "question", "response",
    "category", "date", "references",
]
MANUAL_FIELDS = ["title", "manufacturer", "product_model", "revision", "document_date"]

# Column / label aliases used to recognise RFI fields in different layouts.
FIELD_ALIASES: dict[str, list[str]] = {
    "rfi_number": ["rfi number", "rfi no", "rfi #", "rfi num", "rfi id", "rfi", "rfi ref",
                   "number", "no", "id", "reference no", "ref no"],
    "project_name": ["project name", "project", "job name", "job", "site", "site name"],
    "contractor": ["contractor", "customer", "client", "general contractor", "gc", "epc",
                   "submitted by", "from", "company", "requested by"],
    "subject": ["rfi subject", "subject", "title", "topic", "summary"],
    "question": ["original question", "rfi question", "question", "request for information",
                 "request", "description", "inquiry", "query", "issue", "details"],
    "response": ["engineering response", "engineer response", "eor response", "response",
                 "answer", "reply", "resolution"],
    "category": ["technical category", "category", "discipline", "type", "system"],
    "date": ["date submitted", "date issued", "response date", "date", "submitted", "issued"],
    "references": ["reference documents", "technical references", "references", "reference",
                   "refs", "spec section", "attachments"],
}
# Aliases too generic to be trusted as labels inside free text.
_TEXT_LABEL_EXCLUDE = {"no", "id", "number", "from", "type", "system", "site", "job", "issue",
                       "details", "title", "summary", "submitted", "issued", "company"}

# Numbered headings such as "4.3 Module Frame Clearance" or "Section 5 - Pre-Drilling".
# The title must start with an upper-case letter so wrapped body lines ("30 degrees ...")
# are not mistaken for headings.
_HEADING_RE = re.compile(
    r"^\s*(?:(?i:section)\s+)?(\d{1,2}(?:\.\d{1,2}){0,3})\.?\s*[-:–]?\s+"
    r"([A-Z][A-Za-z0-9 ,&/\-()'’]{2,90})\s*$"
)


@dataclass
class ExtractedSection:
    text: str
    page: int | None = None
    section_number: str = ""
    section_title: str = ""


@dataclass
class ExtractedDocument:
    source: str
    file_type: str
    sections: list[ExtractedSection] = field(default_factory=list)
    tables: list[pd.DataFrame] = field(default_factory=list)
    properties: dict[str, str] = field(default_factory=dict)
    page_count: int | None = None

    @property
    def full_text(self) -> str:
        return "\n\n".join(s.text for s in self.sections if s.text.strip())

    @property
    def is_tabular(self) -> bool:
        return bool(self.tables) and not any(s.text.strip() for s in self.sections)


class DocumentProcessingError(RuntimeError):
    pass


# ---------------------------------------------------------------------------
# Raw text extraction
# ---------------------------------------------------------------------------

def _clean(text: str) -> str:
    text = (text or "").replace("\x00", " ").replace(" ", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _match_heading(line: str) -> tuple[str, str] | None:
    line = line.strip()
    if not line or len(line) > 110 or line.endswith((".", ",", ";")):
        return None
    m = _HEADING_RE.match(line)
    if not m:
        return None
    title = m.group(2).strip()
    if len(title.split()) > 12 or re.match(r"^\d", title):
        return None
    # Reject measurement-like lines such as "2 degrees" or "25 mm".
    if re.match(r"^(mm|cm|m|in|ft|deg|degrees|n|nm|kn|psi|%)\b", title, re.IGNORECASE):
        return None
    return m.group(1), title


def split_into_sections(text: str, page: int | None, current: tuple[str, str] = ("", "")
                        ) -> tuple[list[ExtractedSection], tuple[str, str]]:
    """Split ``text`` on numbered headings, carrying the active heading across pages."""
    sections: list[ExtractedSection] = []
    number, title = current
    buffer: list[str] = []

    def flush():
        body = _clean("\n".join(buffer))
        if body:
            sections.append(ExtractedSection(body, page, number, title))

    for line in text.splitlines():
        heading = _match_heading(line)
        if heading:
            flush()
            buffer = [line.strip()]
            number, title = heading
        else:
            buffer.append(line)
    flush()
    return sections, (number, title)


def _extract_pdf(path: Path) -> ExtractedDocument:
    import pymupdf

    doc = ExtractedDocument(source=path.name, file_type="pdf")
    try:
        with pymupdf.open(path) as pdf:
            doc.page_count = pdf.page_count
            meta = pdf.metadata or {}
            doc.properties = {k: str(v) for k, v in meta.items() if v}
            current = ("", "")
            for index, page in enumerate(pdf, start=1):
                text = page.get_text("text", sort=True)
                page_sections, current = split_into_sections(text, index, current)
                doc.sections.extend(page_sections)
    except Exception as exc:  # pymupdf raises several exception types
        raise DocumentProcessingError(f"Could not read PDF {path.name}: {exc}") from exc
    if not doc.full_text.strip():
        raise DocumentProcessingError(
            f"No text could be extracted from {path.name}. Scanned PDFs need OCR before indexing."
        )
    return doc


def _docx_paragraph_has_page_break(paragraph) -> bool:
    xml = paragraph._element.xml
    return 'w:type="page"' in xml or "lastRenderedPageBreak" in xml


def _extract_docx(path: Path) -> ExtractedDocument:
    import docx

    try:
        document = docx.Document(str(path))
    except Exception as exc:
        raise DocumentProcessingError(f"Could not read DOCX {path.name}: {exc}") from exc

    doc = ExtractedDocument(source=path.name, file_type="docx")
    props = document.core_properties
    doc.properties = {k: str(v) for k, v in {
        "title": props.title, "author": props.author, "subject": props.subject,
        "keywords": props.keywords,
    }.items() if v}

    page = 1
    has_breaks = any(_docx_paragraph_has_page_break(p) for p in document.paragraphs)
    number, title = "", ""
    buffer: list[str] = []
    buffer_page = page

    def flush():
        body = _clean("\n".join(buffer))
        if body:
            doc.sections.append(ExtractedSection(body, buffer_page if has_breaks else None, number, title))

    for paragraph in document.paragraphs:
        text = paragraph.text.strip()
        style = (paragraph.style.name or "").lower() if paragraph.style is not None else ""
        heading = _match_heading(text) if text else None
        if text and style.startswith("heading") and not heading:
            heading = ("", text)
        if heading:
            flush()
            buffer, buffer_page = [text], page
            number, title = heading
        elif text:
            buffer.append(text)
        if has_breaks and _docx_paragraph_has_page_break(paragraph):
            page += 1
    flush()

    for table in document.tables:
        rows = [[cell.text.strip() for cell in row.cells] for row in table.rows]
        if len(rows) >= 2 and len(rows[0]) >= 2:
            header = [h or f"column_{i}" for i, h in enumerate(rows[0])]
            doc.tables.append(pd.DataFrame(rows[1:], columns=header))
            table_text = "\n".join(" | ".join(r) for r in rows)
            doc.sections.append(ExtractedSection(table_text, None, number, title))
    doc.page_count = page if has_breaks else None
    return doc


def _extract_txt(path: Path) -> ExtractedDocument:
    raw = path.read_bytes()
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    doc = ExtractedDocument(source=path.name, file_type="txt")
    doc.sections, _ = split_into_sections(text, None)
    return doc


def _extract_table(path: Path) -> ExtractedDocument:
    doc = ExtractedDocument(source=path.name, file_type=path.suffix.lower().lstrip("."))
    try:
        if path.suffix.lower() == ".csv":
            frames = [pd.read_csv(path, dtype=str, keep_default_na=False, encoding_errors="replace")]
        else:
            frames = list(pd.read_excel(path, sheet_name=None, dtype=str).values())
    except Exception as exc:
        raise DocumentProcessingError(f"Could not read table {path.name}: {exc}") from exc
    for frame in frames:
        frame = frame.fillna("").dropna(how="all")
        frame = frame.loc[:, [c for c in frame.columns if not str(c).startswith("Unnamed")]]
        if not frame.empty:
            doc.tables.append(frame)
    return doc


def extract_document(path: str | Path) -> ExtractedDocument:
    """Extract text sections (and tables) from a supported document."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix not in SUPPORTED_EXTENSIONS:
        raise DocumentProcessingError(
            f"Unsupported file type {suffix!r}. Supported: {', '.join(sorted(SUPPORTED_EXTENSIONS))}"
        )
    if suffix == ".pdf":
        return _extract_pdf(path)
    if suffix == ".docx":
        return _extract_docx(path)
    if suffix in {".txt", ".md"}:
        return _extract_txt(path)
    return _extract_table(path)


# ---------------------------------------------------------------------------
# Chunking
# ---------------------------------------------------------------------------

def chunk_text(text: str, size_words: int = 220, overlap_words: int = 40) -> list[str]:
    """Split text into overlapping chunks, preferring paragraph / sentence boundaries."""
    text = _clean(text)
    if not text:
        return []
    words = text.split()
    if len(words) <= size_words:
        return [text]
    pieces = re.split(r"(?<=[.!?])\s+|\n+", text)
    chunks: list[str] = []
    current: list[str] = []
    for piece in pieces:
        piece_words = piece.split()
        if not piece_words:
            continue
        if len(current) + len(piece_words) > size_words and current:
            chunks.append(" ".join(current))
            current = current[-overlap_words:] if overlap_words else []
        while len(piece_words) > size_words:  # very long sentence
            take = size_words - len(current)
            current.extend(piece_words[:take])
            piece_words = piece_words[take:]
            chunks.append(" ".join(current))
            current = current[-overlap_words:] if overlap_words else []
        current.extend(piece_words)
    if current and (not chunks or " ".join(current) not in chunks[-1]):
        chunks.append(" ".join(current))
    return chunks


# ---------------------------------------------------------------------------
# Field normalisation helpers
# ---------------------------------------------------------------------------

def _norm(label: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9#]+", " ", str(label).lower())).strip()


def normalize_date(value: str) -> str:
    value = str(value or "").strip()
    if not value:
        return ""
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        return value
    try:
        parsed = pd.to_datetime(value, errors="coerce")
    except (ValueError, TypeError):
        return value
    if parsed is None or pd.isna(parsed):
        return value
    return parsed.strftime("%Y-%m-%d")


def map_columns(columns: list[str]) -> dict[str, str]:
    """Map RFI field name -> source column using exact and then partial alias matches."""
    normalized = {col: _norm(col) for col in columns}
    mapping: dict[str, str] = {}
    used: set[str] = set()
    # Pass 1: exact alias match (aliases ordered from most to least specific).
    for field_name, aliases in FIELD_ALIASES.items():
        for alias in aliases:
            match = next((c for c, n in normalized.items() if n == alias and c not in used), None)
            if match:
                mapping[field_name] = match
                used.add(match)
                break
    # Pass 2: partial match for long aliases.
    for field_name, aliases in FIELD_ALIASES.items():
        if field_name in mapping:
            continue
        for alias in (a for a in aliases if len(a) > 3):
            match = next((c for c, n in normalized.items() if alias in n and c not in used), None)
            if match:
                mapping[field_name] = match
                used.add(match)
                break
    return mapping


def _finalize_rfi(record: dict, source: str, index: int) -> dict:
    record = {k: str(record.get(k, "") or "").strip() for k in RFI_FIELDS} | {
        k: v for k, v in record.items() if k not in RFI_FIELDS
    }
    record["date"] = normalize_date(record["date"])
    if record["rfi_number"]:
        record["rfi_number"] = re.sub(r"\s+", "", record["rfi_number"]).rstrip(".:,")
    if not record["subject"] and record["question"]:
        first = re.split(r"(?<=[.?!])\s", record["question"], maxsplit=1)[0]
        record["subject"] = first[:90]
    warnings = []
    if not record["category"]:
        category, _ = classify(" ".join([record["subject"], record["question"], record["response"]]))
        record["category"] = category
        warnings.append("category inferred automatically")
    for key, label in (("rfi_number", "RFI number"), ("question", "question"), ("response", "engineering response"),
                       ("date", "date"), ("project_name", "project name")):
        if not record[key]:
            warnings.append(f"missing {label}")
    if not record["rfi_number"]:
        record["rfi_number"] = f"{Path(source).stem}-{index + 1}"
    record["source"] = source
    record["record_index"] = index
    record["extraction_warnings"] = "; ".join(warnings)
    return record


def _records_from_table(frame: pd.DataFrame, source: str, start_index: int) -> list[dict]:
    mapping = map_columns([str(c) for c in frame.columns])
    if "question" not in mapping and "subject" not in mapping:
        return []
    unmapped = [c for c in frame.columns if c not in mapping.values()]
    records = []
    for row_number, (_, row) in enumerate(frame.iterrows()):
        record = {f: str(row[c]) if c in row else "" for f, c in mapping.items()}
        if not any(record.get(f, "").strip() for f in ("question", "subject", "response")):
            continue
        extra = [f"{c}: {row[c]}" for c in unmapped if str(row[c]).strip()]
        if extra:
            record["additional_info"] = "; ".join(extra)
        records.append(_finalize_rfi(record, source, start_index + row_number))
    return records


def _label_regex() -> re.Pattern:
    aliases = sorted(
        {a for al in FIELD_ALIASES.values() for a in al if a not in _TEXT_LABEL_EXCLUDE},
        key=len, reverse=True,
    )
    pattern = "|".join(re.escape(a).replace(r"\ ", r"[\s_]+") for a in aliases)
    return re.compile(rf"^\s*[*_#>\-\s]*({pattern})\s*\.?\s*[*_]*\s*[:#\-–]\s*(.*)$", re.IGNORECASE)


_LABEL_RE = _label_regex()
_ALIAS_TO_FIELD = {a: f for f, al in FIELD_ALIASES.items() for a in al}


def _field_for_label(label: str) -> str | None:
    return _ALIAS_TO_FIELD.get(_norm(label).replace("_", " "))


def parse_labelled_fields(text: str) -> dict[str, str]:
    """Parse ``Label: value`` blocks (values may continue over several lines)."""
    fields: dict[str, list[str]] = {}
    current: str | None = None
    for line in text.splitlines():
        m = _LABEL_RE.match(line)
        field_name = _field_for_label(m.group(1)) if m else None
        if field_name and (field_name not in fields or field_name in ("question", "response")):
            current = field_name
            fields.setdefault(current, [])
            if m.group(2).strip():
                fields[current].append(m.group(2).strip())
        elif current:
            fields[current].append(line.strip())
    return {k: _clean("\n".join(v)) for k, v in fields.items()}


_RFI_START_RE = re.compile(
    r"^\s*[*_#>\s]*RFI[\s_]*(?:No\.?|Number|Num\.?|#|ID|Ref\.?)?\s*[:#\-–]?\s*"
    r"([A-Z]{0,6}[\-_]?\d[\w\-/.]*)",
    re.IGNORECASE | re.MULTILINE,
)


def extract_rfi_records(doc: ExtractedDocument) -> list[dict]:
    """Extract historical RFI records from a tabular or free-text document."""
    records: list[dict] = []
    for frame in doc.tables:
        records.extend(_records_from_table(frame, doc.source, len(records)))
    if records and doc.file_type in {"csv", "xlsx", "xls"}:
        return records

    text = doc.full_text
    if not text.strip():
        return records
    starts = [m for m in _RFI_START_RE.finditer(text)]
    blocks: list[tuple[str, str]] = []
    if starts:
        for i, m in enumerate(starts):
            end = starts[i + 1].start() if i + 1 < len(starts) else len(text)
            blocks.append((m.group(1), text[m.start():end]))
    else:
        blocks.append(("", text))

    seen_numbers = {r["rfi_number"] for r in records}
    for number, block in blocks:
        fields = parse_labelled_fields(block)
        if number and not fields.get("rfi_number"):
            fields["rfi_number"] = number
        elif fields.get("rfi_number"):
            token = re.match(r"([A-Za-z0-9][\w\-/.]*)", fields["rfi_number"])
            fields["rfi_number"] = token.group(1) if token else fields["rfi_number"]
        if not fields.get("question") and not fields.get("response"):
            if len(blocks) > 1:
                continue
            fields["question"] = _clean(block)
        if fields.get("rfi_number") in seen_numbers:
            continue
        record = _finalize_rfi(fields, doc.source, len(records))
        seen_numbers.add(record["rfi_number"])
        records.append(record)
    return records


# ---------------------------------------------------------------------------
# Installation manual metadata
# ---------------------------------------------------------------------------

def _first(pattern: str, text: str, flags=re.IGNORECASE | re.MULTILINE) -> str:
    m = re.search(pattern, text, flags)
    return m.group(1).strip().strip("*_ ") if m else ""


def extract_manual_metadata(doc: ExtractedDocument) -> dict[str, str]:
    """Best-effort extraction of manual title, manufacturer, model and revision."""
    head = "\n".join(s.text for s in doc.sections[:6])[:4000]
    meta = {
        "title": doc.properties.get("title", ""),
        "manufacturer": _first(r"^\s*Manufacturer\s*[:\-]\s*(.+)$", head),
        "product_model": _first(r"^\s*(?:Product|Tracker Model|Model|Product Model|System)\s*[:\-]\s*(.+)$", head),
        "revision": _first(r"^\s*(?:Document\s+)?Rev(?:ision)?\.?\s*[:\-]\s*([A-Za-z0-9][\w.\-]{0,8})", head),
        "document_date": normalize_date(_first(r"^\s*(?:Revision\s+|Issue\s+|Document\s+)?Date\s*[:\-]\s*(.+)$", head)),
    }
    if not meta["revision"]:
        meta["revision"] = _first(r"\bRev(?:ision)?\.?\s+([A-Z0-9]{1,3}(?:\.\d+)?)\b", head, re.MULTILINE)
    if not meta["revision"]:
        meta["revision"] = _first(r"[_\-\s]rev[_\-\s]?([A-Za-z0-9]{1,4})(?:[_\-.\s]|$)", doc.source)
    if not meta["manufacturer"]:
        meta["manufacturer"] = _first(r"^\s*(?:©|\(c\)|Copyright)\s*(?:\d{4}\s*)?(.+)$", head)
    if not meta["title"]:
        for line in head.splitlines():
            line = line.strip()
            if len(line.split()) >= 3 and not _LABEL_RE.match(line) and ":" not in line:
                meta["title"] = line[:120]
                break
    if not meta["title"]:
        meta["title"] = Path(doc.source).stem.replace("_", " ")
    meta["revision"] = meta["revision"].upper()
    warnings = [f"missing {k.replace('_', ' ')}" for k in ("manufacturer", "product_model", "revision") if not meta[k]]
    meta["extraction_warnings"] = "; ".join(warnings)
    return meta
