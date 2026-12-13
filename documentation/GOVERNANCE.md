# Governance and human-in-the-loop safeguards

| # | Requirement | Implementation |
|---|---|---|
| 1 | Human approval before a response is final | Drafts are created with status `DRAFT_PENDING_REVIEW`. Approval requires a reviewer name, non-empty final text and an explicit attestation (`InteractionStore.approve`); nothing is ever auto-approved. |
| 2 | Flag contradictory historical responses | `detect_contradictory_rfis`: same category, similar subject, similarity ≥ 0.55, opposite decisions (accepted vs not acceptable) or disjoint requirement values with the same unit. |
| 3 | Conflicting document revisions | Other indexed revisions of the key sections are fetched; `detect_revision_conflicts` compares their values and names the latest revision. |
| 4 | Historical practice vs current requirements | Historical RFIs are labelled "past project-specific decision" in prompts and the UI; `detect_outdated_history` flags RFIs based on a section that changed in a later revision; older manual revisions are labelled "superseded". |
| 5 | Unsupported assumptions | Every number+unit in the assessment/response must appear in the RFI or the sources, otherwise it is listed and marked `[UNVERIFIED]`. Model-reported assumptions are shown. Unknown RFI numbers are flagged. |
| 6 | Structural safety / engineering judgement | Safety-critical terms (embedment, load, wind, weld, drilling, refusal, out of plumb, slope, substitution ...) trigger "additional engineering review". |
| 7 | Audit log | `logs/audit_log.jsonl` (append-only): drafts, chat answers, approvals, feedback, metadata corrections, ingestion and removal. |
| 8 | Record supporting references | Each draft stores cited and retrieved references; the audit entry lists them. |
| 9 | Documents cannot override instructions | Sources are wrapped in delimited SOURCE blocks described as untrusted data; instruction-like phrases are removed and reported; delimiter sequences are neutralised. |
| 10 | Uploaded documents are untrusted | Same as 9; uploads stay local and are git-ignored. |

Additional safeguards:

* **No invented references.** Citations shown to the user are built from stored metadata only. Tags the
  model invents are removed; plain-text references are mapped only to retrieved sources.
* **Local-only inference.** Non-local Ollama hosts and `-cloud` models are rejected in configuration and in
  the client; the UI hides cloud models.
* **Feedback is not knowledge.** Corrections and suggested matches are stored for review only and never
  change the indexed documents.
* **Never authorises work.** The system prompt forbids approving designs or authorising construction;
  every output carries the "DRAFT - not for construction" disclaimer.

## Known limitations

* Small local models (3B) can still misread evidence. The governance layer flags unsupported values and
  conflicts but cannot prove that a sentence is logically correct - engineering review remains essential.
* Decision-polarity and conflict detection are heuristic and can produce false positives/negatives.
* Scanned PDFs need OCR before ingestion.
* Thresholds were calibrated on synthetic data; validate on your own (non-public) data before relying on
  the confidence classes.
