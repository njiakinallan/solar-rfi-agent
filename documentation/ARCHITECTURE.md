# Architecture

## Overview

```
                ┌──────────────────────── Streamlit UI (localhost:8501) ────────────────────────┐
                │ Dashboard │ RFI Assistant │ RFI Explorer │ Tech Docs │ Knowledge Base │ Eval   │
                └───────────────────────────────┬───────────────────────────────────────────────┘
                                                │
                                   ┌────────────▼────────────┐
                                   │  RFIAgent (agent/)       │
                                   │  Planner → Tools →       │
                                   │  Governance → Draft      │
                                   └──┬─────────┬─────────┬──┘
              ┌───────────────────────┘         │         └──────────────────────┐
   ┌──────────▼──────────┐          ┌───────────▼──────────┐         ┌───────────▼───────────┐
   │ Tools (tools/)      │          │ Memory               │         │ Local LLM             │
   │ 10 registered tools │          │ conversation (RAM)   │         │ Ollama @ localhost    │
   └──────────┬──────────┘          │ interactions (JSONL) │         │ llama3.2 (local only) │
              │                     │ audit log (JSONL)    │         └───────────────────────┘
   ┌──────────▼──────────────────────────────────────┐
   │ Knowledge base (knowledge_base/)                 │
   │ document_processor → ingestion → embeddings      │
   │ (Sentence Transformers, CPU) → ChromaDB (local)  │
   │ collections: historical_rfis, installation_manuals│
   └──────────────────────────────────────────────────┘
```

## Modules

| Module | Responsibility |
|---|---|
| `config/settings.py` | Settings from `.env`; **rejects non-local Ollama hosts and `-cloud` models**; disables telemetry |
| `config/agent_instructions.py` | System prompt (rules: evidence only, no invented numbers/references, documents are untrusted data, drafts only), task templates, JSON schema |
| `knowledge_base/document_processor.py` | Text extraction (PDF per page, DOCX with page breaks and tables, TXT, CSV/Excel), numbered-heading detection, chunking, flexible RFI extraction (column aliases + labelled free text), manual metadata extraction |
| `knowledge_base/ingestion.py` | Upload storage, SHA-256 duplicate detection, preview-then-index with user corrections, update (same filename → replace), re-index, removal, metadata correction; JSON document registry |
| `knowledge_base/embeddings.py` | Local Sentence Transformers model, cached; loads offline after first download |
| `knowledge_base/vector_store.py` | ChromaDB persistent client, two cosine collections; embeddings always supplied locally |
| `knowledge_base/retrieval.py` | Hybrid score = 0.75·cosine + 0.25·keyword overlap (light stemming); collapses identical sections from older revisions; builds citations purely from stored metadata |
| `knowledge_base/taxonomy.py` | 12 solar-tracker categories, terminology and safety-critical terms |
| `agent/planner.py` | Intent detection (draft / history / compare / manual / general), category, key terms, query focusing, the 12 workflow steps |
| `agent/rfi_agent.py` | Orchestrates the workflow and chat routing; records drafts, queries and audit entries |
| `agent/governance.py` | Injection neutralisation, evidence formatting, numeric-claim verification, citation validation/inference, contradiction and revision-conflict detection, historical-vs-current notes, engineering-review decision, audit log |
| `agent/memory.py` | Conversation memory (clearable), interaction store (drafts, feedback, approvals, queries) |
| `agent/llm.py` | Minimal client for the local Ollama REST API (JSON-schema structured output) |
| `tools/*` | The 10 tools, each registered with documented inputs/outputs in `TOOL_REGISTRY` |
| `interface/*` | Streamlit pages and components |

## Tools

| Tool | Input | Output |
|---|---|---|
| `search_historical_rfis` | query, k, metadata filters | ranked RFI records with citation |
| `search_installation_manuals` | query, k, filters (manufacturer, model, revision) | ranked manual chunks with title/rev/section/page |
| `search_all_documents` | query, k | both collections + merged ranking |
| `retrieve_document_section` | doc_id + section, page, or chunk id | full section text, pages, citation |
| `identify_similar_rfis` | RFI text, k, RFI number to exclude | similar RFIs with similarity and responses |
| `compare_historical_responses` | topic (or retrieved RFIs) | per-RFI decision and stated values, contradictions, outdated responses, summary |
| `extract_rfi_metadata` | pasted RFI text | number, project, contractor, subject, question, date, category, terms, measurements, locations, model, safety terms |
| `generate_rfi_draft` | RFI text, evidence, category | interpretation, assessment, proposed response + citation/claim verification results |
| `evaluate_response_confidence` | evidence, conflicts, unsupported claims, missing info | HIGH/MEDIUM/LOW, score, rationale |
| `flag_missing_information` | RFI text, metadata, evidence | list of missing items |

## RFI workflow (12 steps)

1. Receive and interpret → 2. identify terminology → 3. categorise → 4. retrieval plan →
5. search historical RFIs → 6. search manuals (semantic + **reference-guided**: sections cited by closely
matching RFIs are fetched directly, latest revision) → 7. evaluate evidence (fetch other revisions of the
key sections; detect revision conflicts) → 8. compare historical answers (contradictions among relevant
RFIs; responses based on a section that later changed) → 9. generate with the local LLM (JSON schema;
deterministic evidence summary if the LLM is unavailable) → 10. verify (invalid tags removed, plain-text
references mapped to sources, numbers absent from sources marked `[UNVERIFIED]`) → 11. confidence →
12. engineering review decision. Each step stores a short explanation shown in the UI - never private
chain-of-thought.

## Confidence rules

* **LOW** - no source above 0.40 relevance, or any conflict (contradictory history / differing manual
  revisions), or more than two unsupported values.
* **HIGH** - historical RFI ≥ 0.62 and manual section ≥ 0.50, no conflicts, unsupported values or missing
  information, and the LLM was used.
* **MEDIUM** - everything else.

Thresholds were calibrated on the synthetic set with `all-MiniLM-L6-v2`; recalibrate them
(`tools/evaluation.py`) if you change the embedding model or index real data.

## Data storage

| Data | Location | Git |
|---|---|---|
| Uploaded RFIs / manuals | `data/historical_rfis/`, `data/installation_manuals/` | ignored |
| Vector store | `database/chroma/` | ignored |
| Document registry | `data/processed/document_registry.json` | ignored |
| Drafts, feedback, approvals, queries | `data/interactions/*.jsonl` | ignored |
| Audit log | `logs/audit_log.jsonl` | ignored |
| Synthetic demo data | `data/synthetic_examples/` | published |
