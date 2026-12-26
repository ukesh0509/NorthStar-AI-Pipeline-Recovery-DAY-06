# Member 3 — test and validation report

The submitted module consumes Member 2's six actual reports from the common dataset; it does not generate new metrics or use test oracle files.

| Test | Expected behavior |
|---|---|
| All six | Validated report for each incident |
| No mutation | Upstream report remains unchanged |
| AI unavailable | Fallback returned |
| Malformed model response | Rejected; fallback |
| Model changes counts | Rejected; deterministic summary retained |
| Valid model hypothesis | Accepted only as hypothesis; deterministic actions retained |
| Unsafe model output | Rejected; fallback |
| Schema drift blocked | Operation not in allowlist; approval required |
| Evidence changed | Validation fails |
| Extra model field | Strict schema rejects it |
| Duplicate input | Rejected |
| Missing evidence | Rejected |

See actual logs in reports/member3/test_results.txt, execution_results.txt, schema_validation.txt, ai_unavailable_execution.txt and ai_unavailable_manifest.json. These tests demonstrate the Member 3 component, not the entire team's final acceptance suite. The configurable model adapter was tested with a mock; no live AI service was used. The Windows user reproduced all 12 tests successfully; the submitted verification logs are independently reproduced against the merged shared input.

## Integration notes
Member 4's existing app.py reads reports/ai_reports.json. The command now writes this exact compatibility path and a matching canonical report in reports/member3. No dashboard or other teammate source file is changed.
