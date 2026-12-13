"""Tools for installation manuals and combined document search."""
from __future__ import annotations

import re
from dataclasses import replace

from knowledge_base.retrieval import RetrievedChunk
from knowledge_base.taxonomy import tokenize
from knowledge_base.vector_store import COLLECTION_MANUALS
from tools.base import ToolContext, tool, where_from_filters


@tool("Semantic + keyword search of installation manuals and engineering documentation.",
      {"query": "str - technical question", "k": "int - max results",
       "filters": "dict - metadata filters, e.g. {'revision': 'C', 'product_model': '...'}"},
      "list[RetrievedChunk] - manual chunks with title, revision, section, page and score")
def search_installation_manuals(ctx: ToolContext, query: str, k: int | None = None, filters: dict | None = None,
                                min_score: float | None = None) -> list[RetrievedChunk]:
    return ctx.retriever.search_manuals(query, k, where_from_filters(filters), min_score)


@tool("Search both knowledge collections and merge results by relevance.",
      {"query": "str - question", "k": "int - max results per collection"},
      "dict - {'historical_rfis': [...], 'installation_manuals': [...], 'merged': [...]} of RetrievedChunk")
def search_all_documents(ctx: ToolContext, query: str, k: int = 5) -> dict[str, list[RetrievedChunk]]:
    rfis = ctx.retriever.search_rfis(query, k)
    manuals = ctx.retriever.search_manuals(query, k)
    merged = sorted(rfis + manuals, key=lambda c: c.score, reverse=True)
    return {"historical_rfis": rfis, "installation_manuals": manuals, "merged": merged}


@tool("Retrieve the complete text of a manual section (or page) with its source reference.",
      {"doc_id": "str - document id", "section_number": "str - e.g. '4.3' (optional)",
       "page": "int - page number (optional)", "chunk_id": "str - a retrieved chunk id (alternative input)"},
      "dict - title, manufacturer, product_model, revision, section_number, section_title, pages, text, citation")
def retrieve_document_section(ctx: ToolContext, doc_id: str = "", section_number: str = "",
                              page: int | str | None = None, chunk_id: str = "") -> dict:
    if chunk_id:
        chunk = ctx.retriever.get(COLLECTION_MANUALS, chunk_id)
        if chunk is None:
            return {"found": False, "error": f"Chunk {chunk_id} not found"}
        doc_id = chunk.metadata.get("doc_id", "")
        section_number = section_number or chunk.metadata.get("section_number", "")
        if not section_number:
            page = chunk.metadata.get("page")
    chunks = ctx.retriever.section_chunks(doc_id, section_number, page)
    if not chunks:
        return {"found": False, "error": "Section not found"}
    first = chunks[0].metadata
    pages = sorted({c.metadata.get("page") for c in chunks if c.metadata.get("page") not in (None, "")})
    # Overlapping chunks repeat words; join while dropping duplicated overlaps.
    text = chunks[0].text
    for c in chunks[1:]:
        overlap = next((n for n in range(min(len(text), len(c.text)), 0, -1) if text.endswith(c.text[:n])), 0)
        text += ("\n" if overlap == 0 else "") + c.text[overlap:]
    return {
        "found": True, "doc_id": doc_id, "title": first.get("title", ""), "manufacturer": first.get("manufacturer", ""),
        "product_model": first.get("product_model", ""), "revision": first.get("revision", ""),
        "section_number": first.get("section_number", ""), "section_title": first.get("section_title", ""),
        "pages": pages, "source": first.get("source", ""), "text": text, "citation": chunks[0].citation(),
        "chunk_ids": [c.id for c in chunks],
    }


def other_revisions_of_sections(ctx: ToolContext, manual_hits: list[RetrievedChunk]) -> list[RetrievedChunk]:
    """Fetch the same section from other indexed revisions of each retrieved manual (for conflict checks)."""
    extra: dict[str, RetrievedChunk] = {}
    seen = {h.id for h in manual_hits}
    for hit in manual_hits:
        m = hit.metadata
        if not (m.get("title") and m.get("section_number")):
            continue
        rows = ctx.retriever.store.get(COLLECTION_MANUALS, where={"$and": [
            {"title": m["title"]}, {"section_number": m["section_number"]}]})
        for row in rows:
            if row["id"] not in seen and row["metadata"].get("revision") != m.get("revision"):
                extra[row["id"]] = RetrievedChunk(row["id"], COLLECTION_MANUALS, row["document"], row["metadata"], 0.0)
    return list(extra.values())


_SECTION_REF = re.compile(r"(?:Section|§)\s*(\d{1,2}(?:\.\d{1,2}){0,3})(?![\d.])", re.IGNORECASE)


def sections_referenced_by_rfis(ctx: ToolContext, rfi_hits: list[RetrievedChunk], min_rfi_score: float = 0.6,
                                weight: float = 0.7) -> list[RetrievedChunk]:
    """Manual sections cited by closely matching historical RFIs (reference-guided retrieval).

    A reference such as "Installation Manual Rev B Section 4.3" is resolved to the indexed document whose
    title best matches the words around it; the latest indexed revision of that section is returned. The
    score is the RFI similarity scaled by ``weight`` and ``metadata['referenced_by']`` names the RFI.
    """
    manuals = ctx.retriever.store.get(COLLECTION_MANUALS)
    by_section: dict[str, list[dict]] = {}
    for row in manuals:
        number = row["metadata"].get("section_number")
        if number:
            by_section.setdefault(number, []).append(row)
    found: dict[str, RetrievedChunk] = {}
    for hit in rfi_hits:
        if hit.score < min_rfi_score:
            continue
        text = " ".join([hit.metadata.get("response", ""), hit.metadata.get("references", "")])
        for match in _SECTION_REF.finditer(text):
            candidates = by_section.get(match.group(1), [])
            if not candidates:
                continue
            context = set(tokenize(text[max(0, match.start() - 60): match.start()]))
            def title_overlap(row):
                return len(context & set(tokenize(row["metadata"].get("title", ""))))
            best_overlap = max(title_overlap(r) for r in candidates)
            if best_overlap == 0 and len({r["metadata"].get("title") for r in candidates}) > 1:
                continue  # ambiguous reference: do not guess which document is meant
            pool = [r for r in candidates if title_overlap(r) == best_overlap]
            row = max(pool, key=lambda r: (str(r["metadata"].get("document_date", "")),
                                           str(r["metadata"].get("revision", ""))))
            score = round(hit.score * weight, 3)
            chunk = RetrievedChunk(row["id"], COLLECTION_MANUALS, row["document"],
                                   {**row["metadata"], "referenced_by": hit.metadata.get("rfi_number", "")}, score)
            if row["id"] not in found or found[row["id"]].score < score:
                found[row["id"]] = chunk
    return sorted(found.values(), key=lambda c: c.score, reverse=True)


def merge_manual_hits(search_hits: list[RetrievedChunk], referenced: list[RetrievedChunk], k: int
                      ) -> list[RetrievedChunk]:
    """Merge semantic hits with referenced sections, keeping the higher score per chunk."""
    merged: dict[str, RetrievedChunk] = {h.id: h for h in search_hits}
    for ref in referenced:
        current = merged.get(ref.id)
        if current is None:
            merged[ref.id] = ref
        elif ref.score > current.score:
            merged[ref.id] = replace(current, score=ref.score, metadata=ref.metadata)
    return sorted(merged.values(), key=lambda c: c.score, reverse=True)[:k]
