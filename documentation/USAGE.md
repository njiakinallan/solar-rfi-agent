# Usage guide

## 1. Build the knowledge base (Knowledge Base page)

* Choose the collection - **Historical RFIs** or **Installation manuals** - and upload PDF, DOCX, TXT,
  CSV or Excel files.
* **RFIs:** the extracted records appear in an editable table (RFI number, project, contractor, subject,
  question, response, category, date, references, warnings). Fix anything wrong, add or delete rows, then
  **Index RFIs**. Logs with different column names (`RFI #`, `Job`, `GC`, `Request`, `Reply` ...) and
  documents with labelled fields (`RFI No:`, `Question:`, `Response:` ...) are recognised. Missing
  categories are inferred and marked.
* **Manuals:** check title, manufacturer, product/model, revision and date, then **Index manual**. Sections
  are detected from numbered headings; page numbers are kept for PDFs and DOCX (page breaks).
* Identical files are detected (SHA-256). Uploading a changed file with the same name **updates** it.
* *Manage documents*: re-process, remove (optionally deleting the file) or correct manual metadata.
* *Maintenance*: load synthetic demo data, back up the database and logs, reset the knowledge base.

## 2. Draft an RFI response (RFI Assistant → Draft RFI Response)

Paste the contractor's question (plus RFI number, project, contractor, tracker model if known) and click
**Generate draft response**. The draft contains:

| Section | Content |
|---|---|
| A | Interpretation of the request |
| B | Similar historical RFIs with their original responses and similarity |
| C | Manual sections: document, revision, section, page, relevance, latest/older revision, "cited by RFI ..." |
| D | Technical assessment, a value table (RFI values vs documented values) and governance notes |
| E | Proposed engineering response (DRAFT) - unsupported values are marked `[UNVERIFIED]` |
| F | References cited, and retrieved-but-not-cited sources |
| G | Confidence HIGH / MEDIUM / LOW with rationale |
| H | Engineering review - human approval always required; additional review recommended when the question is safety-critical, confidence is not HIGH, conflicts exist, values are unsupported or information is missing |

The *Agent workflow* expander shows what was done at each of the 12 steps.

**Review:** mark useful / not useful, submit a corrected response, flag incorrect references, suggest a
better historical match. **Approve:** edit the final text, enter your name, tick the attestation and
click *Approve draft*. Approval is recorded in `data/interactions/approvals.jsonl` and the audit log.
Feedback never modifies the knowledge base.

## 3. Conversation (RFI Assistant → Conversation)

Examples:
* *Have we previously answered an RFI concerning the minimum allowable clearance between the tracker
  torque tube and the module frame?* → historical search + summary with `[H#]` citations
* *Based on our installation manuals, what is the recommended installation procedure for the torque tube?*
  → manual lookup with `[M#]` citations
* *Compare the historical responses concerning pile embedment requirements.* → comparison table,
  contradictions flagged
* *Help me draft a response to this contractor's RFI: ...* → full structured draft. If you pasted the RFI
  in the previous message, "Help me draft a response to this RFI" uses it.

The conversation keeps recent context; **Clear conversation** in the sidebar resets it.

## 4. Agent configuration (sidebar)

Local model (only installed, non-cloud models are listed), temperature, number of RFIs/manual sections
to retrieve, and *Use local LLM* (off = fast evidence summaries without generation).

## 5. Explore

* **Historical RFI Explorer:** semantic search, filters (category, project, contractor, source, date
  range), details, similar RFIs, and metadata correction (re-embeds the record).
* **Technical Documentation:** section search with manufacturer/model/revision filters, full-section view,
  and browsing by document and section.

## 6. Evaluation & Feedback

Agent performance (drafts by confidence, review/unsupported/LLM rates), user feedback and approvals,
retrieval-quality results (saved report or a quick in-app run), and the audit log.

## Command-line utilities

```powershell
.venv\Scripts\python.exe scripts\load_demo_data.py [--reset]
.venv\Scripts\python.exe scripts\run_evaluation.py [--no-llm] [--model qwen2.5:3b]
.venv\Scripts\python.exe scripts\backup_database.py
.venv\Scripts\python.exe scripts\generate_synthetic_data.py
.venv\Scripts\python.exe scripts\check_publish_safety.py
```
