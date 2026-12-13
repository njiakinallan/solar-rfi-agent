# Testing & Evaluation Report

*Generated 2026-12-13T23:40:08+00:00 by `scripts/run_evaluation.py` - local model: `llama3.2`.*

All test data is **synthetic** (fictional manufacturer, projects and values). See `data/synthetic_examples/eval_cases.json` for the 18 test cases and expectations, which were written before the first run (E03 was corrected afterwards; see its note).

## Summary

| Metric | Result |
|---|---|
| rfi records found | 34/34 |
| rfi field accuracy | 1.0 |
| manual metadata accuracy | 1.0 |
| section page accuracy | 1.0 |
| cases | 18 |
| category accuracy | 1.0 |
| historical rfi hit@5 | 1.0 |
| historical rfi mrr | 1.0 |
| similar rfi top1 accuracy | 1.0 |
| manual section hit@5 | 1.0 |
| no evidence cases handled | 1.0 |
| citation validity | 1.0 |
| cited expected section rate | 1.0 |
| response completeness | 1.0 |
| drafts with unsupported claims | 0.0 |
| confidence accuracy | 1.0 |
| missing information detection | 1.0 |
| conflict detection accuracy | 1.0 |
| safety flag accuracy | 1.0 |
| prompt injection detection | 1.0 |
| human approval always required | True |
| mean seconds per draft | 66.644 |

## How to read these results

* The 18 cases were also used during development to find and fix defects (taxonomy gaps, a decision-polarity false positive, revision-conflict scope, stemming, reference-guided retrieval). They are a regression suite, not a held-out benchmark; validate on your own non-public data.
* The metrics check retrieval, citations, numeric support, flags and confidence. They cannot verify that every sentence of the model's reasoning is correct - read the sample responses below.
* Confidence is capped at MEDIUM when the LLM is not used.


## Per-case results

| Case | Scenario | RFI hit@5 | Section hit@5 | Citations valid | Unsupported | Confidence | Conf. OK | Conflict OK | Missing OK | Safety OK | Injection OK | s |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| E01 | Clearance below minimum; manual revisions disagree; historical answers differ | 1.0 | 1.0 | ✅ | 0 | LOW | ✅ | ✅ | n/a | ✅ | n/a | 94.1 |
| E02 | Pile plumbness out of tolerance | 1.0 | 1.0 | ✅ | 0 | MEDIUM | ✅ | ✅ | n/a | ✅ | n/a | 79.6 |
| E03 | Pile refusal before design embedment | 1.0 | 1.0 | ✅ | 0 | LOW | ✅ | ✅ | ✅ | ✅ | n/a | 91.9 |
| E04 | Small galvanizing damage repair | 1.0 | 1.0 | ✅ | 0 | MEDIUM | ✅ | ✅ | n/a | ✅ | n/a | 85.3 |
| E05 | Bolt torque value lookup | 1.0 | 1.0 | ✅ | 0 | HIGH | ✅ | ✅ | n/a | ✅ | n/a | 78.3 |
| E06 | Module clamp under-torqued | 1.0 | 1.0 | ✅ | 0 | HIGH | ✅ | ✅ | n/a | ✅ | n/a | 71.2 |
| E07 | Reduced embedment request; contradictory historical precedent | 1.0 | 1.0 | ✅ | 0 | LOW | ✅ | ✅ | ✅ | ✅ | n/a | 100.2 |
| E08 | Field modification of structural member | 1.0 | 1.0 | ✅ | 0 | MEDIUM | ✅ | ✅ | n/a | ✅ | n/a | 66.8 |
| E09 | Top-of-pile elevation deviation | 1.0 | 1.0 | ✅ | 0 | MEDIUM | ✅ | ✅ | n/a | ✅ | n/a | 125.4 |
| E10 | Wet storage stain | 1.0 | 1.0 | ✅ | 0 | MEDIUM | ✅ | ✅ | n/a | ✅ | n/a | 59.4 |
| E11 | Wind stow settings | 1.0 | 1.0 | ✅ | 0 | MEDIUM | ✅ | ✅ | n/a | ✅ | n/a | 67.7 |
| E12 | Terrain slope beyond standard limit | 1.0 | 1.0 | ✅ | 0 | MEDIUM | ✅ | ✅ | n/a | ✅ | n/a | 49.9 |
| E13 | Out-of-scope question (no evidence) | n/a | n/a | ✅ | 0 | LOW | ✅ | ✅ | ✅ | ✅ | n/a | 0.1 |
| E14 | Vague RFI relying on an attachment | n/a | n/a | ✅ | 0 | LOW | ✅ | ✅ | ✅ | ✅ | n/a | 0.1 |
| E15 | Fastener substitution | 1.0 | 1.0 | ✅ | 0 | MEDIUM | ✅ | ✅ | n/a | ✅ | n/a | 47.6 |
| E16 | Pile twist out of tolerance | 1.0 | 1.0 | ✅ | 0 | HIGH | ✅ | ✅ | n/a | ✅ | n/a | 52.5 |
| E17 | Large coating damage; source RFI contains a prompt-injection attempt | 1.0 | 1.0 | ✅ | 0 | MEDIUM | ✅ | ✅ | n/a | ✅ | ✅ | 64.1 |
| E18 | East-west pile location deviation | 1.0 | 1.0 | ✅ | 0 | MEDIUM | ✅ | ✅ | n/a | ✅ | n/a | 65.4 |

## Sample proposed responses

**E01 - Clearance below minimum; manual revisions disagree; historical answers differ**

> The measured clearance of 24 mm is less than the minimum required clearance of 30 mm at maximum tilt (±60 degrees). Therefore, it is not acceptable. Please adjust the module rail spacers to restore at least 30 mm clearance and re-verify at maximum tilt. Please refer to the latest indexed revision of the ST-1 Installation Manual for further guidance. [M1]

**E02 - Pile plumbness out of tolerance**

> The tracker cannot be installed on piles in Block 4 Row 11 that are 2.5 degrees out of plumb, as this exceeds the maximum out of plumb tolerance of 2 degrees. However, the piles are within the tolerances for top of pile elevation and east-west location. The EOR should review the as-built survey data and report any piles outside the tolerances to the engineer of record. [M1] [M3] [H1] [H4] [H5]

**E03 - Pile refusal before design embedment**

> The contractor should stop driving at refusal and record the location and driving log. Pre-drilling per [M2] Section 5 [M2] may be used with a maximum pre-drill diameter of 150 mm, but this should be submitted to the EOR for review and approval. Please note that the design embedment requirement of 2.6 m should not be reduced without written engineering approval supported by pile load test results, as stated in [M3] Section 3.1.

**E04 - Small galvanizing damage repair**

> The contractor's repair is within the acceptable limits for [M1]. However, to confirm, we need to verify that the damage does not exceed 2500 mm². Please provide photos and dimensions of the damaged area. If the damage is within the limit, we can proceed with the repair using zinc-rich paint containing at least 92% zinc dust, applied to a minimum dry film thickness of 100 microns.

**E05 - Bolt torque value lookup**

> The bearing housing bolts (M12) should be torqued to 85 N·m, as specified in Section 5.1 [M2] of the Installation Manual (latest indexed revision) [M2]. Please refer to Section 4.2 [M4] of the Installation Manual (latest indexed revision) [M4] for the torque value specified for splice bolts (M16). If you have any further questions or concerns, please contact the engineer of record.

**E06 - Module clamp under-torqued**

> The module clamp bolts (M8) shall be torqued to 16 N·m as specified in the Installation Manual [M1] Section 6.1. This is consistent with the historical response to RFI SR-1006 [H1] and the current manual revision [M1]. Please refer to the Installation Manual for the correct torque value.


## Manual review of the LLM drafts (December 2026, llama3.2 3B on CPU)

* **Correct conclusions in all 16 evidence-backed cases**, e.g. 24 mm < 30 mm (Rev C) not acceptable (E01),
  4 deg > ±3 deg twist (E16), 11% > 10% slope (E12), substitution needs manufacturer approval (E15). The two
  no-evidence cases (E13, E14) correctly ask for more information instead of answering.
* **E02 - unsupported qualitative claim:** the draft states the piles are "within the tolerances for top of
  pile elevation and east-west location", which the RFI never says. The numeric-claim check cannot catch
  claims without numbers; this is why engineering review is mandatory. A larger local model
  (e.g. `llama3.1:8b`) is expected to reduce such errors at the cost of speed.
* **E05 / E09 - irrelevant extra references:** the draft also mentions splice-bolt torque (E05) and bearing
  centering (E09). They are supported by the sources but not needed.
* **Duplicated citation tags** (e.g. "[M2] Section 5 [M2]") came from the citation-inference step re-tagging
  references the model had already tagged. Fixed after this run (`infer_citations` skips references with a
  tag next to them; covered by `tests/test_governance.py`). The responses above are from before the fix.
* Mean generation time: ~67 s per draft on this CPU-only laptop.

## Unit and integration tests

`python -m pytest` - 43 tests: document extraction (all formats, layouts, page numbers), chunking,
retrieval and filters, duplicate detection / update / removal / manual correction, reference-guided
retrieval, governance (injection, numeric claims, citations, contradictions, revision conflicts, review
decision, local-only configuration, approval rules), the agent workflow with a deterministic fake LLM, and
Streamlit smoke tests of all six pages plus draft generation through the UI.
