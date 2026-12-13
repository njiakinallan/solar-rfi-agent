# ☀️ Solar Construction RFI Assistant

A **local, free and open-source AI agent** that helps structural and mechanical engineers in the solar
tracker industry answer contractor **Requests for Information (RFIs)**. It finds similar historical RFIs,
retrieves the relevant installation-manual sections, compares past answers, and prepares a structured,
source-referenced **draft** response for human engineering review.

> **Everything runs on your Windows computer.** The language model runs in [Ollama](https://ollama.com)
> on `localhost`, embeddings run locally with Sentence Transformers, and the knowledge base is a local
> ChromaDB. No paid APIs, no cloud inference, no API keys, no billing.

> ⚠️ **Drafts only.** The assistant never issues official responses, approves structural designs or
> authorizes construction. Every draft must be approved by an authorized engineer.

---

## Features

| Area | What it does |
|---|---|
| **RFI draft generation** | 12-step workflow producing sections **A-H**: interpretation, similar historical RFIs, manual sections (title, revision, section, page), technical assessment, proposed response, references, confidence (HIGH / MEDIUM / LOW) and engineering-review recommendation |
| **Conversational assistant** | Ask about past RFIs, manual procedures, or compare historical responses; answers cite `[H#]` (historical RFI) and `[M#]` (manual) sources |
| **Two knowledge collections** | `historical_rfis` (one record per RFI) and `installation_manuals` (section- and page-aware chunks) |
| **Flexible ingestion** | PDF, DOCX, TXT, CSV and Excel; RFI logs with any column naming or labelled free text; metadata preview and manual correction before indexing; duplicate detection; update and removal |
| **Governance** | Unsupported numbers flagged `[UNVERIFIED]`, invented citations removed, contradictory historical answers and conflicting manual revisions detected, historical practice distinguished from the current revision, safety-critical questions flagged, prompt-injection text in documents neutralised, append-only audit log, named human approval with attestation |
| **Feedback** | Useful / not useful, corrected responses, incorrect references, better historical matches - stored locally, never changing the knowledge base |
| **Dashboard** | 6 pages: Dashboard, RFI Assistant, Historical RFI Explorer, Technical Documentation, Knowledge Base, Evaluation & Feedback |

## Technology (all free / open source)

| Component | Choice | License |
|---|---|---|
| Language | Python 3.11+ (tested on 3.14) | PSF |
| Local LLM runtime | Ollama (local models only; `-cloud` models are refused) | MIT |
| Default model | `llama3.2` (3B, ~2 GB, CPU-friendly) - alternatives `qwen2.5:3b` (Apache-2.0), `phi3.5` (MIT) | Llama 3.2 Community License |
| Embeddings | Sentence Transformers `all-MiniLM-L6-v2` (CPU) | Apache-2.0 |
| Vector store | ChromaDB (persistent, local, telemetry off) | Apache-2.0 |
| UI | Streamlit (bound to `localhost`, usage stats off) | Apache-2.0 |
| Documents | PyMuPDF, python-docx, pandas, openpyxl | AGPL-3.0 / MIT / BSD / MIT |

## Quick start (Windows)

```powershell
# 1. Install Ollama (free): https://ollama.com/download/windows   then:
ollama pull llama3.2

# 2. Install the project (creates .venv, installs dependencies, checks Ollama + model)
powershell -ExecutionPolicy Bypass -File scripts\install.ps1      # or double-click install.bat

# 3. (optional) load the synthetic demo data
.venv\Scripts\python.exe scripts\load_demo_data.py

# 4. Start everything (starts `ollama serve` if needed, then opens http://localhost:8501)
powershell -ExecutionPolicy Bypass -File scripts\run_app.ps1      # or double-click start_app.bat
```

In **VS Code**: open the folder, select the `.venv` interpreter, and press **F5** on
*"Solar RFI Agent (Streamlit)"*. Full instructions: [documentation/INSTALLATION.md](documentation/INSTALLATION.md).

## Using it

1. **Knowledge Base** page - upload historical RFI logs and installation manuals, review/correct the
   extracted metadata, then index. (Or click *Load synthetic demo data*.)
2. **RFI Assistant → Draft RFI Response** - paste a contractor RFI and generate a draft. Review the
   evidence, governance notes and confidence, give feedback, edit, and approve with your name.
3. **RFI Assistant → Conversation** - e.g. *"Have we previously answered an RFI concerning the minimum
   allowable clearance between the tracker torque tube and the module frame?"*
4. **Historical RFI Explorer / Technical Documentation** - search, filter, open full manual sections.
5. **Evaluation & Feedback** - drafts by confidence, feedback, approvals, retrieval-quality results, audit log.

Details: [documentation/USAGE.md](documentation/USAGE.md). On a CPU, a full draft takes about 1-2 minutes.

## Project structure

```
solar_rfi_agent/
├── app.py                      Streamlit entry point (6 pages)
├── config/                     settings (local-only enforcement), system prompt & templates
├── agent/                      rfi_agent (12-step workflow), planner, memory, governance, llm (Ollama), services
├── knowledge_base/             document_processor, ingestion, embeddings, vector_store, retrieval, taxonomy
├── tools/                      the 10 agent tools + registry (rfi_search, manual_search, response_generator, evaluation)
├── interface/                  dashboard, chat, pages, components, state
├── data/synthetic_examples/    SYNTHETIC demo manuals, RFI logs, ground truth, 18 evaluation cases
├── data/{historical_rfis,installation_manuals,processed,interactions}/   local only (git-ignored)
├── database/                   local ChromaDB (git-ignored)
├── scripts/                    install, Ollama setup/model download, run, demo data, evaluation, backup, publish
├── tests/                      43 pytest tests (extraction, retrieval, governance, agent, UI smoke tests)
└── documentation/              architecture, installation, usage, governance, deployment, publishing, testing report
```

Architecture and data flow: [documentation/ARCHITECTURE.md](documentation/ARCHITECTURE.md).

## Testing

```powershell
.venv\Scripts\python.exe -m pytest                         # 43 tests, ~1 minute
.venv\Scripts\python.exe scripts\run_evaluation.py         # 18 synthetic RFI cases with the local LLM
.venv\Scripts\python.exe scripts\run_evaluation.py --no-llm  # retrieval/governance only, seconds
```

Latest results: [documentation/TESTING_REPORT.md](documentation/TESTING_REPORT.md).

## Data confidentiality

* Only **synthetic** demonstration data (fictional manufacturer "Sunvale", fictional projects) is in this
  repository. Real RFIs, manuals, the vector database, logs and feedback are git-ignored.
* Run `python scripts/check_publish_safety.py` before every push.
* Uploaded documents are treated as untrusted reference material; instructions inside them are ignored.

See [documentation/GOVERNANCE.md](documentation/GOVERNANCE.md).

## Deployment

The supported deployment target is your own Windows computer. A public demo would need somewhere to run
the LLM; free hosting tiers either cannot run Ollama or would put uploaded documents on third-party
servers. See [documentation/DEPLOYMENT.md](documentation/DEPLOYMENT.md). The GitHub repository can be
published without deploying any inference backend.

## License

**Recommended: MIT** for this project's own code (see [LICENSE](LICENSE)). Notes:
PyMuPDF is AGPL-3.0 - fine for internal and open-source use; for a closed-source commercial distribution
obtain a PyMuPDF commercial license or replace it. The Llama 3.2 model weights are under the Llama 3.2
Community License (free; acceptable-use policy applies); Apache-2.0 alternatives such as `qwen2.5:3b` work
without code changes.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Publishing instructions: [documentation/GITHUB_PUBLISHING.md](documentation/GITHUB_PUBLISHING.md).
