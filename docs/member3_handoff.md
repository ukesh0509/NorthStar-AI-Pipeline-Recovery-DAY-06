# Member 3 — AI root-cause analysis and recovery advisory

## Run
From team repository root, with Python 3.10+, no dependency installation:
```
python run_member3.py --input "%TEMP%\northstar_member2_incidents.json" --mode fallback
python -m unittest discover -s tests/member3 -v
```
If Member 2's work is already merged, `python run_member3.py` automatically reads reports/member2/incident_results.json; otherwise it reads the operating system's temporary handoff file. For other input locations use --input. Unit tests use the committed Member 2 report if available, or the temporary handoff.

## Workflow
Member 2 deterministic rule JSON -> validate six unique IDs -> produce cautious diagnosis -> deterministic advisory actions -> allowlist check -> schema validate -> Member 4 handoff.
The source summary and evidence refs are copied verbatim (never calculated by a model). Numeric values, severity, and impact remain with Member 2. No execution, approval or SQL/shell operations are exposed. The separate mode manifest tracks allowed operations and required human approval. Member 4 must use Member 2's actual human approval enforcement and never trust the advisory manifest as authorization.

## Outputs
- reports/member3/ai_incident_reports.json: array of six strict incident-report.schema.json objects.
- reports/ai_reports.json: identical compatibility copy for Member 4's existing dashboard, which reads this path.
- reports/member3/incidents/INC-01.json through INC-06.json: individually consumable objects.
- reports/member3/diagnosis_manifest.json: provenance SHA256, modes, reasons, configured allowlist and NOT_EXECUTED.
- reports/member3/diagnosis_summary.csv: severity and confidence/mode summary.
- reports/member3/test_results.txt: actual automated test run from package preparation against Siddiq's branch.
- reports/member3/schema_validation.txt: independent JSON Schema validation.
- reports/member3/ai_unavailable_manifest.json: actual no-endpoint fallback run.
- reports/member3/execution_results.txt: actual package preparation run.

The demo fallback is clearly marked and has no external model requirements. A cause is a hypothesis, not confirmed infrastructure failure. Schema mapping remains BLOCKED because the supplied config does not allow it; payment reconciliation is a review/worklist only, not transaction mutation. In late arrivals, evidence identifies candidate records, not proven missing target records.

## Optional generative AI
Only use with an authorized model endpoint and synthetic handoff. Configure MEMBER3_AI_URL (full chat-completions endpoint), MEMBER3_AI_MODEL, and if needed MEMBER3_AI_KEY privately in the environment. Then explicitly run `python run_member3.py --mode ai`. This sends the selected incident summary, metric context, evidence references and incident logs to the configured endpoint; no dataset rows or credentials are sent as context. HTTPS or loopback HTTP only. Output must be JSON with likely_cause and confidence, and cannot authorize actions. If endpoint/config is absent, unavailable or output malformed/unsafe, the deterministic fallback is used. No live endpoint has been tested in this package; a mock provider and timeout/invalid-output tests were executed. Never commit keys; no provider configuration is required by the hackathon fallback mode.

## Member 4 integration
Read reports/member3/ai_incident_reports.json, join by incident_id to reports/member2/incident_results.json, and display summary, evidence references, likely cause, recommendations, risks, confidence and hypothesis label. Display mode from diagnosis_manifest.json. Only Member 2's approved proposals and Member 4's allowlisted local recovery executor may perform state changes.

## Member 5 integration
Rerun the 12 tests and check that all output objects validate, source is unchanged, missing AI falls back, and schema recovery is blocked. Tests cover all six, unchanged evidence, malformed reports, injected unsafe model response and missing/duplicate inputs. Scope is member 3, not final integrated team acceptance testing.
