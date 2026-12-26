# Shared module integration contract

All team members must use these common file names, keys and meanings. Keep this contract stable during integration.

## Data ownership and paths

- Member 1 owns ingestion/staging and schema/config loading. Input paths are listed in `config/pipeline_config.json`.
- Member 2 owns deterministic incident detection and calculated metrics. Use `run_id` and `incident_id` consistently; never use AI text for numeric values.
- Member 3 consumes Member 2's rule results, metrics and evidence references. AI output must validate against `contracts/incident_report.schema.json`.
- Member 4 consumes incident reports and emits recovery actions conforming to `contracts/recovery_action.schema.json`. Any state-changing demo action must have `requires_human_approval: true`.
- Member 5 validates all six incidents against `tests/oracles/` and records test/audit evidence. Oracle files are not runtime input.

## Incident identifiers

Use exactly `INC-01`, `INC-02`, `INC-03`, `INC-04`, `INC-05`, and `INC-06`. Run IDs are `RUN-INC-01` through `RUN-INC-06`.

## Numeric calculation rules

- Net order amount = `quantity * unit_price - discount`.
- Duplicate count = number of rows beyond the first row for each business key.
- For payment reconciliation, compare successful payments only; pending payments do not satisfy a paid-order reference.
- For an order with multiple successful payment rows, identify duplicate rows and compare the first row for amount-match evaluation; report the duplicates separately.
- Never let an AI model generate or override counts, totals, severity thresholds or reconciliation variance.

## Recovery safety

- Never modify `data/raw/`.
- Write simulated output under `data/recovery/` or a temporary target.
- Require a human approval decision before any state-changing simulation.
- Log approver identity/role, timestamp, incident, action, batch, before metrics and after metrics.
- AI may recommend actions but must never execute SQL, shell commands or pipeline operations.

## Recommended common result shape

A deterministic incident result should include `incident_id`, `run_id`, `rule_id`, `severity`, `status`, `metrics`, and `evidence_refs`. AI then adds the fields defined in `incident_report.schema.json`; it must not change deterministic metrics.
