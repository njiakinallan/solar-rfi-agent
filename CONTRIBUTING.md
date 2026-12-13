# Contributing

Thanks for helping improve the Solar RFI Agent.

## Ground rules

1. **Free and local only.** No paid APIs, cloud LLMs, hosted vector databases or dependencies that need
   billing or an API key. New dependencies must be open source and work offline after installation.
2. **No real data.** Never commit real RFIs, manuals, project names, customer data or secrets. Tests and
   examples use the synthetic data in `data/synthetic_examples/` (regenerate it with
   `scripts/generate_synthetic_data.py`). Run `python scripts/check_publish_safety.py` before pushing.
3. **Safety behaviour is a feature.** Changes must keep: drafts-only output, mandatory human approval,
   citation validation, unsupported-value flagging and untrusted-document handling.

## Development setup

```powershell
powershell -ExecutionPolicy Bypass -File scripts\install.ps1
.venv\Scripts\python.exe -m pytest
.venv\Scripts\python.exe scripts\run_evaluation.py --no-llm
```

## Pull requests

* One focused change per PR, with tests (`tests/`) for new behaviour.
* All tests pass; evaluation metrics do not regress (include the summary in the PR if retrieval or
  governance changed).
* Update the documentation in `documentation/` and the README when behaviour changes.
* Describe any change to confidence thresholds and how it was validated.

## Adding a tool

Implement it in `tools/`, decorate it with `@tool(description, inputs, output)` so it appears in
`TOOL_REGISTRY`, call it from `agent/rfi_agent.py`, and add a test.
