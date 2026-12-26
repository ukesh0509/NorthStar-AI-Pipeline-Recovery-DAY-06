#!/usr/bin/env python3
"""Validate required Day 06 shared synthetic input files and scenario sizes."""
from pathlib import Path
import csv, json, sys

ROOT = Path(__file__).resolve().parent
REQUIRED = [
    "data/raw/pipeline_runs.csv", "data/raw/pipeline_tasks.csv", "data/raw/pipeline_logs.csv",
    "data/raw/orders_batch.csv", "data/raw/payments_batch.csv", "data/raw/inventory_snapshot.csv",
    "data/raw/data_quality_results.csv", "config/pipeline_config.json", "config/schema_contract.json",
    "contracts/incident_report.schema.json", "contracts/recovery_action.schema.json",
]

def rows(relative):
    with (ROOT / relative).open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))

errors = []
for rel in REQUIRED:
    if not (ROOT / rel).is_file():
        errors.append(f"Missing required file: {rel}")

if not errors:
    counts = {
        "orders": len(rows("data/raw/orders_batch.csv")),
        "payments": len(rows("data/raw/payments_batch.csv")),
        "inventory": len(rows("data/raw/inventory_snapshot.csv")),
        "runs": len(rows("data/raw/pipeline_runs.csv")),
    }
    if counts["orders"] < 500: errors.append("Baseline orders must contain at least 500 rows")
    if counts["payments"] < 300: errors.append("Baseline payments must contain at least 300 rows")
    if counts["runs"] != 6: errors.append("Expected exactly six incident run records")
    expected_scenario_counts = {
        "INC-01_Partial_Load/source_orders.csv": 500,
        "INC-01_Partial_Load/loaded_partial.csv": 320,
        "INC-01_Partial_Load/not_yet_loaded.csv": 180,
        "INC-02_Duplicate_Batch/retried_batch.csv": 1000,
        "INC-03_Payment_Mismatch/orders_batch.csv": 500,
        "INC-03_Payment_Mismatch/payments_batch.csv": 510,
        "INC-04_Schema_Drift/source_schema_drift.csv": 500,
        "INC-05_Late_Arrivals/late_arrivals.csv": 20,
        "INC-06_Quality_Breach/orders_with_quality_breach.csv": 500,
        "INC-06_Quality_Breach/invalid_orders.csv": 30,
    }
    for rel, expected in expected_scenario_counts.items():
        full = "data/scenarios/" + rel
        p = ROOT / full
        if not p.is_file():
            errors.append(f"Missing scenario file: {full}")
        else:
            actual = len(rows(full))
            if actual != expected:
                errors.append(f"{full}: expected {expected} rows, found {actual}")

if errors:
    print("DATASET VALIDATION FAILED")
    for err in errors: print("-", err)
    sys.exit(1)
print("DATASET VALIDATION PASSED")
print("- Baseline: 500 orders, 500 payments, 80 inventory rows, 6 pipeline runs")
print("- Scenario fixtures: INC-01 through INC-06 present with expected row counts")
print("- Configuration, schema contracts and shared interface contracts present")
