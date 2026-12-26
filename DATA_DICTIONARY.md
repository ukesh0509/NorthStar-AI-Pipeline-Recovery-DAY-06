# Data dictionary – Day 06 shared dataset

All data is synthetic and generated with seed `606`. Dates and business names/IDs do not represent real people or transactions.

## Core inputs (`data/raw/`)

| File | Purpose | Key notes |
|---|---|---|
| `pipeline_runs.csv` | One row per pipeline execution / incident run | Counts are intentionally configured to represent the six supplied incidents.
| `pipeline_tasks.csv` | Stage-level task metrics | Includes task status, duration, rows read and written.
| `pipeline_logs.csv` | Operational evidence | Error codes/messages identify the six scenarios.
| `orders_batch.csv` | Clean baseline order data | 500 unique `order_id` rows. Net order amount = `quantity * unit_price - discount`.
| `payments_batch.csv` | Clean baseline payment data | 500 successful payments, one per order, with matching amounts.
| `inventory_snapshot.csv` | Product inventory snapshot | 80 products across warehouses.
| `data_quality_results.csv` | Deterministic quality check summaries | Includes failures intentionally associated with the six incident runs.

## Configuration (`config/`)

- `pipeline_config.json`: input paths, thresholds, retry limit, allowed reversible demo operations and safety settings.
- `schema_contract.json`: expected columns and data types for core business inputs.

## Incident fixtures (`data/scenarios/`)

Each `INC-*` directory contains the specific sample input to reproduce that incident. See `data/scenario_index.csv`. `tests/oracles/` contains expected results for test assertions; do not feed oracle files into the incident detector or AI diagnosis as input evidence.

## Counting conventions

- Duplicate rows = excess rows beyond the first occurrence of a business key.
- INC-03 missing payment references = paid orders without a successful payment row; pending payments do not count as successful.
- INC-03 duplicate successful payment rows = excess successful rows for an order reference.
- INC-03 amount mismatch = compare the first successful payment per order against `quantity * unit_price - discount`. The five deliberately mismatched payments are each 2.50 higher.
- INC-05 late arrivals = records whose event `order_date` is earlier than the supplied last-successful watermark while their arrival timestamp is after the watermark.
- INC-06 defect groups are deliberately non-overlapping: 10 invalid dates, 8 missing customer keys, 7 missing product keys, and 5 negative quantities.

## Important

Treat `data/raw/` as read-only. Perform all simulated recovery in a separate staging/recovery directory. Require explicit human approval before any simulated state-changing operation.
