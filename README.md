# Day 06 – Shared Synthetic Dataset Pack

This is the **single common dataset pack** for all five team members working on the AI-Powered Autonomous Data Pipeline Recovery & Reliability Platform. Everyone should download/use the same version and avoid making personal copies with changed schemas.

## Contents

- Eight required input files in `data/raw/` (500 orders and 500 clean baseline payments).
- `config/pipeline_config.json` and `config/schema_contract.json`.
- Six isolated incident fixtures in `data/scenarios/`. INC-04 contains a complete 500-row drifted dataset; INC-06 contains both the 500-row mixed input and a 30-row invalid-only extract.
- Expected test outcomes in `tests/oracles/`. These are test-only expected values, not runtime inputs.
- `DATA_DICTIONARY.md` and `data/scenario_index.csv`.
- `generate_datasets.py` to recreate the same data using random seed 606.

## Team usage

| Member | Use these files / areas |
|---|---|
| Member 1 – Pipeline & Data | All `data/raw/` inputs; INC-01, INC-02, INC-04, INC-05 fixtures; schema/config.
| Member 2 – Reliability | All raw inputs; pipeline logs/tasks/quality results; all six scenario fixtures; reconciliation fixtures.
| Member 3 – AI Diagnosis | Consume incident evidence/metrics produced by Member 2; do not use oracle files as diagnosis evidence.
| Member 4 – Recovery & UI | Consume incident JSON/results; use scenario inputs and write simulated outputs only to a separate recovery folder.
| Member 5 – Testing & Audit | Use all scenario fixtures and `tests/oracles/` to assert exact outcomes; test AI-offline mode and approval/audit flows.

## Required input files

`pipeline_runs.csv`, `pipeline_tasks.csv`, `pipeline_logs.csv`, `orders_batch.csv`, `payments_batch.csv`, `inventory_snapshot.csv`, `data_quality_results.csv`, and `pipeline_config.json` are all included (the config is under `config/`). `schema_contract.json` is also included.

## Quick start

1. Extract this ZIP at the root of your project repository.
2. Keep `data/raw/` unchanged.
3. Load the baseline inputs from `data/raw/`.
4. Reproduce an incident by loading the corresponding folder under `data/scenarios/INC-*` instead of mixing incident fixtures into the clean baseline.
5. Compare detector/recovery results against the relevant `tests/oracles/INC-*_expected.json`.
6. Store all outputs under your own `data/recovery/`, `reports/`, and `screenshots/` directories.

## Scenario coverage

| Incident | Fixture | Expected issue |
|---|---|---|
| INC-01 | `INC-01_Partial_Load` | 500 source rows, 320 loaded, 180 unconfirmed.
| INC-02 | `INC-02_Duplicate_Batch` | 1,000 rows after retry, 500 unique business keys, 500 excess duplicate rows.
| INC-03 | `INC-03_Payment_Mismatch` | 500 paid orders, 30 without successful payment, 10 excess successful payment rows, 5 amount mismatches.
| INC-04 | `INC-04_Schema_Drift` | `order_date` renamed to `order_timestamp`; `quantity` changed from integer to string.
| INC-05 | `INC-05_Late_Arrivals` | 20 event records earlier than watermark, arriving after it.
| INC-06 | `INC-06_Quality_Breach` | 30 invalid rows across four non-overlapping quality defects.

## Safety

All information is synthetic. No production connection is configured. Never allow the AI model to execute SQL, shell commands or recovery operations. Any state-changing simulation must be local, reversible, approval-gated, and written outside `data/raw/`.
