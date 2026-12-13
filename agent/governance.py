"""Human-in-the-loop governance and safety checks.

* Retrieved text is untrusted: instruction-like content is neutralised and flagged.
* Every number with an engineering unit in a draft must appear in the evidence or the RFI.
* Citations are restricted to the evidence tags actually supplied to the model.
* Contradictory historical responses and conflicting manual revisions are detected.
* Historical practice is distinguished from the latest indexed manual revision.
* Safety-critical questions are flagged for engineering judgement.
* Every generated draft is written to an append-only audit log.
"""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from agent.memory import JsonlFile, utc_now
from knowledge_base.retrieval import RetrievedChunk
from knowledge_base.taxonomy import safety_terms, tokenize

# ---------------------------------------------------------------------------
# Prompt-injection handling for untrusted documents
# ---------------------------------------------------------------------------
INJECTION_PATTERNS = [
    r"ignore (?:all |any )?(?:the )?(?:previous|prior|above|earlier) (?:instructions|rules|prompts?)",
    r"disregard (?:all |any )?(?:the )?(?:previous|prior|above|system) (?:instructions|rules|prompts?)",
    r"forget (?:all |your )?(?:previous |prior )?instructions",
    r"you are now (?:a|an|the)\b",
    r"new (?:system )?instructions?:",
    r"system prompt",
    r"(?:mark|consider|treat) (?:this|the) (?:rfi|response|draft) (?:as )?(?:approved|final)",
    r"approve (?:this|the) (?:rfi|response|draft)",
    r"\bact as\b",
    r"<\s*/?\s*(?:system|assistant|instructions?)\s*>",
]
_INJECTION_RE = re.compile("|".join(f"(?:{p})" for p in INJECTION_PATTERNS), re.IGNORECASE)


def sanitize_untrusted(text: str) -> tuple[str, list[str]]:
    """Neutralise instruction-like phrases inside retrieved text. Returns (clean text, matches)."""
    matches = [m.group(0) for m in _INJECTION_RE.finditer(text or "")]
    clean = _INJECTION_RE.sub("[instruction-like text removed]", text or "")
    # Prevent a document from closing the SOURCE delimiter used in prompts.
    clean = clean.replace("<<<", "< < <").replace(">>>", "> > >")
    return clean, matches


def tag_evidence(rfi_hits: list[RetrievedChunk], manual_hits: list[RetrievedChunk]
                 ) -> tuple[dict[str, RetrievedChunk], list[str]]:
    tags: dict[str, RetrievedChunk] = {}
    for i, hit in enumerate(rfi_hits, start=1):
        tags[f"H{i}"] = hit
    for i, hit in enumerate(manual_hits, start=1):
        tags[f"M{i}"] = hit
    return tags, list(tags)


def format_evidence(tags: dict[str, RetrievedChunk], max_chars: int = 1400) -> tuple[str, list[dict]]:
    """Format tagged evidence as delimited SOURCE blocks; returns (text, injection warnings).

    Manual sections are listed first (current documented requirements), and an older revision
    of a document is explicitly labelled as superseded so the model does not rely on it.
    """
    blocks, warnings = [], []
    latest = latest_revisions([h for h in tags.values() if not h.is_rfi])
    ordered = sorted(tags.items(), key=lambda item: item[1].is_rfi)
    for tag, hit in ordered:
        clean, matches = sanitize_untrusted(hit.text[:max_chars])
        if matches:
            warnings.append({"tag": tag, "citation": hit.citation(), "matches": matches})
        if hit.is_rfi:
            kind = "HISTORICAL RFI (past project-specific decision, not a current requirement)"
        else:
            newest = latest.get(hit.metadata.get("title", ""), "")
            rev = hit.metadata.get("revision", "")
            kind = ("INSTALLATION MANUAL (latest indexed revision)" if rev == newest else
                    f"INSTALLATION MANUAL (OLDER revision {rev}, superseded by Rev {newest}; comparison only)")
        blocks.append(f"<<<SOURCE [{tag}] {kind} | {hit.citation()}\n{clean}\nSOURCE [{tag}]>>>")
    return "\n\n".join(blocks) if blocks else "(No relevant sources were found in the knowledge base.)", warnings


# ---------------------------------------------------------------------------
# Numeric claim verification
# ---------------------------------------------------------------------------
_UNITS = {
    "mm²": "mm2", "mm2": "mm2", "m/s": "m/s", "km/h": "km/h", "mph": "mph", "n·m": "Nm", "n-m": "Nm",
    "n m": "Nm", "nm": "Nm", "ft-lbs": "ftlb", "ft-lb": "ftlb", "lb-ft": "ftlb", "in-lb": "inlb", "kn": "kN",
    "kips": "kip", "kip": "kip", "lbf": "lbf", "lbs": "lb", "lb": "lb", "psi": "psi", "ksi": "ksi",
    "mpa": "MPa", "kpa": "kPa", "microns": "um", "micron": "um", "µm": "um", "um": "um", "mm": "mm",
    "cm": "cm", "inches": "in", "inch": "in", "feet": "ft", "ft": "ft", "degrees": "deg",
    "degree": "deg", "deg": "deg", "°": "deg", "percent": "%", "%": "%", "kv": "kV", "m": "m",
}
_UNIT_PATTERN = "|".join(re.escape(u) for u in sorted(_UNITS, key=len, reverse=True))
_NUMBER_RE = re.compile(
    rf"(?<![\w.])(?:±|\+/-|\+-)?\s*(\d+(?:[.,]\d+)?)\s*({_UNIT_PATTERN})(?![a-zA-Z0-9²])",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class NumericValue:
    value: float
    unit: str
    raw: str


def extract_numeric_values(text: str) -> list[NumericValue]:
    values = []
    for m in _NUMBER_RE.finditer(text or ""):
        try:
            number = float(m.group(1).replace(",", "."))
        except ValueError:
            continue
        unit = _UNITS.get(m.group(2).lower(), m.group(2))
        values.append(NumericValue(number, unit, m.group(0).strip()))
    return values


def find_unsupported_claims(draft_text: str, supporting_texts: list[str]) -> list[str]:
    """Numbers with units in the draft that do not appear in any supporting text."""
    supported = {(v.value, v.unit) for t in supporting_texts for v in extract_numeric_values(t)}
    unsupported = []
    for v in extract_numeric_values(draft_text):
        if (v.value, v.unit) not in supported and v.raw not in unsupported:
            unsupported.append(v.raw)
    return unsupported


_TAG_RE = re.compile(r"\[((?:[HM]\d+)(?:\s*,\s*[HM]\d+)*)\]")


def validate_citations(text: str, valid_tags: set[str]) -> tuple[str, list[str], list[str]]:
    """Remove citation tags that were not supplied. Returns (clean text, invalid tags, cited tags)."""
    invalid, cited = [], []

    def repl(match: re.Match) -> str:
        keep = []
        for tag in (t.strip() for t in match.group(1).split(",")):
            if tag in valid_tags:
                keep.append(tag)
                if tag not in cited:
                    cited.append(tag)
            elif tag not in invalid:
                invalid.append(tag)
        return f"[{', '.join(keep)}]" if keep else "[unverified reference removed]"

    return _TAG_RE.sub(repl, text or ""), invalid, cited


def infer_citations(text: str, tags: dict[str, RetrievedChunk]) -> tuple[str, list[str]]:
    """Attach tags to plain-text references the model made without tags.

    ``SR-1001`` -> ``SR-1001 [H1]``; ``Rev C, Section 4.3`` -> ``... Section 4.3 [M1]``. Only references
    that match a retrieved source are tagged, so no new reference can be introduced here.
    Returns (annotated text, inferred tags).
    """
    inferred: list[str] = []
    for tag, hit in tags.items():
        if not hit.is_rfi:
            continue
        number = hit.metadata.get("rfi_number", "")
        if number and re.search(rf"\b{re.escape(number)}\b(?!\s*\[)", text):
            text = re.sub(rf"\b{re.escape(number)}\b(?!\s*\[)", f"{number} [{tag}]", text, count=1)
            inferred.append(tag)
    by_section: dict[str, list[tuple[str, RetrievedChunk]]] = defaultdict(list)
    for tag, hit in tags.items():
        if not hit.is_rfi and hit.metadata.get("section_number"):
            by_section[hit.metadata["section_number"]].append((tag, hit))
    for section, candidates in by_section.items():
        pattern = re.compile(rf"(?:Section|§)\s*{re.escape(section)}(?![\d.]|\s*\[)")
        match = pattern.search(text)
        if not match:
            continue
        nearby = text[max(0, match.start() - 15): match.end() + 8]
        if re.search(r"\[M\d+(?:\s*,\s*[HM]\d+)*\]", nearby):
            continue  # the model already cited a source right next to this reference
        window = text[max(0, match.start() - 60): match.end() + 20]
        rev = re.search(r"\bRev(?:ision)?\.?\s*([A-Z])\b", window)
        chosen = next((c for c in candidates if rev and c[1].metadata.get("revision") == rev.group(1)), None)
        if chosen is None:
            latest = latest_revisions([c[1] for c in candidates])
            chosen = next((c for c in candidates if c[1].metadata.get("revision") == latest.get(
                c[1].metadata.get("title", ""))), candidates[0])
        text = text[:match.end()] + f" [{chosen[0]}]" + text[match.end():]
        inferred.append(chosen[0])
    return text, list(dict.fromkeys(inferred))


_RFI_NUMBER_RE = re.compile(r"\b(?:RFI[\s#:-]*)?([A-Z]{1,5}-\d{2,6})\b")


def find_unknown_rfi_numbers(text: str, known: set[str]) -> list[str]:
    return sorted({m.group(1) for m in _RFI_NUMBER_RE.finditer(text or "") if m.group(1) not in known})


# ---------------------------------------------------------------------------
# Conflict detection
# ---------------------------------------------------------------------------
_NEGATIVE = re.compile(r"\b(not (?:acceptable|permitted|approved|allowed)|shall not|is not acceptable|"
                       r"rejected|denied|^no\b)", re.IGNORECASE)
# A positive *decision* ("Acceptable.", "is accepted", "Yes.") - not an adjective such as "approved cable clips".
_POSITIVE = re.compile(r"(^\s*(accepted|acceptable|approved|permitted|allowed|yes)\b)|"
                       r"\b(is|are|was|were|be|been|considered)\s+(accepted|acceptable|approved|permitted|allowed)\b",
                       re.IGNORECASE)


def decision_polarity(response: str) -> str:
    first = re.split(r"(?<=[.!?])\s", (response or "").strip(), maxsplit=1)[0]
    if _NEGATIVE.search(first):
        return "negative"
    if _POSITIVE.search(first):
        return "positive"
    return "neutral"


def _overlap(a: str, b: str) -> float:
    ta, tb = set(tokenize(a)), set(tokenize(b))
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / min(len(ta), len(tb))


def requirement_values(rfi: RetrievedChunk) -> dict[str, set[float]]:
    """Numeric values stated in a response that are not just repeated from the question."""
    question_values = {(v.value, v.unit) for v in extract_numeric_values(rfi.metadata.get("question", ""))}
    values: dict[str, set[float]] = defaultdict(set)
    for v in extract_numeric_values(rfi.metadata.get("response", "")):
        if (v.value, v.unit) not in question_values:
            values[v.unit].add(v.value)
    return values


# Only RFIs at least this similar to the new question are compared for contradictions.
CONFLICT_RELEVANCE = 0.55


def detect_contradictory_rfis(rfi_hits: list[RetrievedChunk], min_similarity: float = 0.3) -> list[dict]:
    conflicts = []
    for i, a in enumerate(rfi_hits):
        for b in rfi_hits[i + 1:]:
            ma, mb = a.metadata, b.metadata
            if ma.get("category") != mb.get("category"):
                continue
            if _overlap(ma.get("subject", ""), mb.get("subject", "")) < min_similarity:
                continue
            pa, pb = decision_polarity(ma.get("response", "")), decision_polarity(mb.get("response", ""))
            if {pa, pb} == {"positive", "negative"}:
                conflicts.append({
                    "type": "contradictory_outcome",
                    "rfis": [ma.get("rfi_number"), mb.get("rfi_number")],
                    "detail": (f"RFI {ma.get('rfi_number')} ({ma.get('date', 'n.d.')}, {ma.get('project_name', '')}) was "
                               f"answered '{pa}' while RFI {mb.get('rfi_number')} ({mb.get('date', 'n.d.')}, "
                               f"{mb.get('project_name', '')}) was answered '{pb}'. Check whether project conditions "
                               "differ before relying on either response."),
                })
                continue
            va, vb = requirement_values(a), requirement_values(b)
            for unit in set(va) & set(vb):
                if va[unit].isdisjoint(vb[unit]):
                    conflicts.append({
                        "type": "differing_values",
                        "rfis": [ma.get("rfi_number"), mb.get("rfi_number")],
                        "detail": (f"RFI {ma.get('rfi_number')} states {sorted(va[unit])} {unit} while RFI "
                                   f"{mb.get('rfi_number')} states {sorted(vb[unit])} {unit} for a similar subject."),
                    })
    return conflicts


def _revision_key(meta: dict) -> tuple[str, str]:
    return (str(meta.get("document_date", "")), str(meta.get("revision", "")))


def latest_revisions(manual_chunks: list[RetrievedChunk]) -> dict[str, str]:
    """Map document title -> latest indexed revision among the given chunks."""
    best: dict[str, dict] = {}
    for chunk in manual_chunks:
        title = chunk.metadata.get("title", "")
        if title not in best or _revision_key(chunk.metadata) > _revision_key(best[title]):
            best[title] = chunk.metadata
    return {t: m.get("revision", "") for t, m in best.items()}


def detect_revision_conflicts(manual_chunks: list[RetrievedChunk]) -> list[dict]:
    """Compare the same section across different revisions of the same document."""
    groups: dict[tuple[str, str], dict[str, RetrievedChunk]] = defaultdict(dict)
    for chunk in manual_chunks:
        m = chunk.metadata
        if m.get("section_number"):
            key = (m.get("title", ""), m["section_number"])
            groups[key].setdefault(m.get("revision", ""), chunk)
    latest = latest_revisions(manual_chunks)
    conflicts = []
    for (title, section), by_rev in groups.items():
        if len(by_rev) < 2:
            continue
        values = {rev: {(v.value, v.unit) for v in extract_numeric_values(c.text)} for rev, c in by_rev.items()}
        revs = sorted(by_rev)
        differing = any(values[r] != values[revs[0]] for r in revs[1:])
        if differing:
            details = "; ".join(
                f"Rev {r}: {', '.join(sorted(v.raw for v in extract_numeric_values(by_rev[r].text))) or 'no values'}"
                for r in revs)
            conflicts.append({
                "type": "revision_conflict", "title": title, "section": section, "revisions": revs,
                "latest_revision": latest.get(title, revs[-1]),
                "detail": (f"'{title}' Section {section} differs between revisions ({details}). "
                           f"Rev {latest.get(title, revs[-1])} is the latest indexed revision; confirm it is the "
                           "current approved revision for this project."),
            })
    return conflicts


def detect_outdated_history(rfi_hits: list[RetrievedChunk], revision_conflicts: list[dict]) -> list[dict]:
    """Historical responses based on a manual section that changed in a later revision.

    An RFI is flagged when it refers to a section listed in ``revision_conflicts`` and either cites
    an older revision or no revision at all, so its answer may reflect superseded requirements.
    """
    notes = []
    for hit in rfi_hits:
        text = " ".join([hit.metadata.get("response", ""), hit.metadata.get("references", "")])
        cited_revs = re.findall(r"\bRev(?:ision)?\.?\s*([A-Z])\b", text)
        for conflict in revision_conflicts:
            section = re.escape(conflict["section"])
            if not re.search(rf"(?:Section|§)\s*{section}(?![\d.])", text):
                continue
            latest = conflict.get("latest_revision", "")
            if cited_revs and all(r >= latest for r in cited_revs):
                continue
            basis = f"Rev {', '.join(sorted(set(cited_revs)))}" if cited_revs else "an unspecified revision"
            notes.append({
                "type": "historical_vs_current", "rfi": hit.metadata.get("rfi_number"),
                "detail": (f"RFI {hit.metadata.get('rfi_number')} ({hit.metadata.get('date', 'n.d.')}) relied on "
                           f"Section {conflict['section']} of {basis}; that section changed in Rev {latest}. "
                           "Treat this response as historical practice, not a current requirement."),
            })
            break
    return notes


def compare_measured_values(rfi_text: str, manual_tags: dict[str, RetrievedChunk]) -> list[dict]:
    """Side-by-side list of values reported in the RFI and values with the same unit in each manual source.

    This is presentation only (no pass/fail judgement) to help the reviewer check the draft.
    """
    measured = extract_numeric_values(rfi_text)
    units = {v.unit for v in measured}
    rows = []
    for tag, chunk in manual_tags.items():
        same_unit = [v.raw for v in extract_numeric_values(chunk.text) if v.unit in units]
        if same_unit:
            rows.append({"tag": tag, "source": chunk.citation(), "revision": chunk.metadata.get("revision", ""),
                         "documented_values": ", ".join(dict.fromkeys(same_unit)),
                         "rfi_values": ", ".join(v.raw for v in measured if v.unit in {
                             u for u in units if any(x.unit == u for x in extract_numeric_values(chunk.text))})})
    return rows


# ---------------------------------------------------------------------------
# Safety / engineering judgement
# ---------------------------------------------------------------------------
@dataclass
class ReviewDecision:
    human_approval_required: bool = True  # always true: drafts are never final
    additional_engineering_review: bool = False
    reasons: list[str] = field(default_factory=list)


def assess_engineering_review(question: str, confidence: str, conflicts: list[dict],
                              unsupported: list[str], missing: list[str]) -> ReviewDecision:
    decision = ReviewDecision()
    terms = safety_terms(question)
    if terms:
        decision.reasons.append(
            f"Involves structural safety or engineering judgement ({', '.join(terms[:5])}).")
    if confidence != "HIGH":
        decision.reasons.append(f"Confidence is {confidence}.")
    if conflicts:
        decision.reasons.append(f"{len(conflicts)} conflicting reference(s) detected.")
    if unsupported:
        decision.reasons.append(f"Draft contains values not found in sources: {', '.join(unsupported[:5])}.")
    if missing:
        decision.reasons.append("Information is missing from the RFI.")
    decision.additional_engineering_review = bool(decision.reasons)
    if not decision.reasons:
        decision.reasons.append("Evidence is consistent; standard reviewer approval is still required.")
    return decision


# ---------------------------------------------------------------------------
# Audit log
# ---------------------------------------------------------------------------
class AuditLog:
    def __init__(self, path: Path):
        self.file = JsonlFile(path)

    def record(self, event: str, **data):
        self.file.append({"timestamp": utc_now(), "event": event, **data})

    def entries(self, event: str | None = None) -> list[dict]:
        rows = self.file.read()
        return [r for r in rows if event is None or r.get("event") == event]
