"""Deterministic incident detection for Day 06.

This module uses only Python's standard library. It reads the shared synthetic
CSV/JSON inputs and writes evidence-backed incident metrics. It never changes
raw data and never executes a recovery action.
"""
from __future__ import annotations

import csv
import json
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Any, Iterable

from src.ingestion import (
    inspect_schema as m1_inspect_schema,
    load_config as m1_load_config,
    read_csv as m1_read_csv,
    read_json as m1_read_json,
    valid_value as m1_valid_value,
)

CENT = Decimal("0.01")
ZERO = Decimal("0")


class DataInputError(RuntimeError):
    """Raised when a required dataset is missing or malformed."""


def _load_pipeline_config(data_root: Path) -> dict[str, Any]:
    try:
        return m1_load_config(data_root)
    except (FileNotFoundError, OSError, ValueError) as exc:
        raise DataInputError(f"Could not load pipeline configuration from {data_root}: {exc}") from exc


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        raise DataInputError(f"Required CSV file not found: {path}")
    try:
        _, rows = m1_read_csv(path)
        return rows
    except (OSError, ValueError) as exc:
        raise DataInputError(f"Could not read {path}: {exc}") from exc


def read_json(path: Path) -> dict[str, Any]:
    if not path.exists():
        raise DataInputError(f"Required JSON file not found: {path}")
    try:
        value = m1_read_json(path)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        raise DataInputError(f"Could not read valid JSON from {path}: {exc}") from exc
    if not isinstance(value, dict):
        raise DataInputError(f"Expected a JSON object in {path}")
    return value


def decimal_value(value: Any, *, default: Decimal | None = None) -> Decimal:
    try:
        return Decimal(str(value).strip())
    except (InvalidOperation, ValueError, AttributeError):
        if default is not None:
            return default
        raise DataInputError(f"Expected a numeric value, received {value!r}")


def money(value: Decimal) -> str:
    return str(value.quantize(CENT, rounding=ROUND_HALF_UP))


def parse_datetime(value: str) -> datetime:
    raw = value.strip()
    if raw.endswith("Z"):
        raw = raw[:-1] + "+00:00"
    parsed = datetime.fromisoformat(raw)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def is_valid_iso_date(value: str) -> bool:
    if not isinstance(value, str):
        return False
    return m1_valid_value(value.strip(), "date")


def order_net_amount(row: dict[str, str]) -> Decimal:
    quantity = decimal_value(row.get("quantity"))
    unit_price = decimal_value(row.get("unit_price"))
    discount = decimal_value(row.get("discount"))
    return (quantity * unit_price - discount).quantize(CENT, rounding=ROUND_HALF_UP)


def duplicate_groups(rows: Iterable[dict[str, str]], key: str) -> dict[str, list[dict[str, str]]]:
    grouped: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in rows:
        grouped[row.get(key, "").strip()].append(row)
    return {business_key: values for business_key, values in grouped.items() if business_key and len(values) > 1}


def unique_products(rows: Iterable[dict[str, str]]) -> list[str]:
    return sorted({row.get("product_id", "").strip() for row in rows if row.get("product_id", "").strip()})


def _load_run_context(data_root: Path, incident_id: str) -> tuple[dict[str, Any], list[str]]:
    config = _load_pipeline_config(data_root)
    source_paths = config["source_paths"]
    runs_rel = source_paths["pipeline_runs"]
    tasks_rel = source_paths["pipeline_tasks"]
    logs_rel = source_paths["pipeline_logs"]
    dq_rel = source_paths["data_quality"]

    run_id = f"RUN-{incident_id}"
    runs = read_csv(data_root / runs_rel)
    run = next((row for row in runs if row.get("run_id") == run_id), None)
    if run is None:
        raise DataInputError(f"No {runs_rel} row found for {run_id}")

    tasks = [row for row in read_csv(data_root / tasks_rel) if row.get("run_id") == run_id]
    logs = [row for row in read_csv(data_root / logs_rel) if row.get("run_id") == run_id]
    quality = [row for row in read_csv(data_root / dq_rel) if row.get("run_id") == run_id]

    try:
        duration_seconds = int((parse_datetime(run["end_time"]) - parse_datetime(run["start_time"])).total_seconds())
    except (KeyError, ValueError, TypeError):
        duration_seconds = None

    failed_tasks = [row for row in tasks if row.get("task_status", "").upper() == "FAILED"]
    warning_tasks = [row for row in tasks if row.get("task_status", "").upper() == "WARNING"]
    skipped_tasks = [row for row in tasks if row.get("task_status", "").upper() == "SKIPPED"]
    failure_stage = failed_tasks[0].get("task_name") if failed_tasks else None
    context = {
        "run_id": run_id,
        "pipeline_name": run.get("pipeline_name"),
        "pipeline_status": run.get("status"),
        "duration_seconds": duration_seconds,
        "source_count": int(run.get("source_count") or 0),
        "processed_count": int(run.get("processed_count") or 0),
        "rejected_count": int(run.get("rejected_count") or 0),
        "loaded_count": int(run.get("loaded_count") or 0),
        "failure_stage": failure_stage,
        "failed_task_count": len(failed_tasks),
        "warning_task_count": len(warning_tasks),
        "skipped_task_count": len(skipped_tasks),
        "tasks": [
            {
                "task_id": row.get("task_id"),
                "task_name": row.get("task_name"),
                "task_status": row.get("task_status"),
                "duration_seconds": int(row.get("duration_seconds") or 0),
                "rows_read": int(row.get("rows_read") or 0),
                "rows_written": int(row.get("rows_written") or 0),
            }
            for row in tasks
        ],
        "logs": [
            {
                "timestamp": row.get("timestamp"),
                "stage": row.get("stage"),
                "severity": row.get("severity"),
                "error_code": row.get("error_code"),
                "message": row.get("message"),
            }
            for row in logs
        ],
        "failed_quality_checks": [
            {
                "rule_name": row.get("rule_name"),
                "checked_count": int(row.get("checked_count") or 0),
                "failed_count": int(row.get("failed_count") or 0),
                "status": row.get("status"),
            }
            for row in quality if row.get("status", "").upper() == "FAIL"
        ],
    }

    refs = [f"{runs_rel}#run_id={run_id}"]
    refs.extend(f"{tasks_rel}#task_id={row.get('task_id')}" for row in tasks)
    refs.extend(f"{logs_rel}#error_code={row.get('error_code')}" for row in logs)
    refs.extend(
        f"{dq_rel}#rule_name={row.get('rule_name')}"
        for row in quality if row.get("status", "").upper() == "FAIL"
    )
    return context, refs


def _make_report(
    *,
    incident_id: str,
    rule_id: str,
    summary: str,
    metrics: dict[str, Any],
    business_impact: dict[str, Any],
    evidence_refs: list[str],
    affected_count: int,
    scope_count: int,
    run_context: dict[str, Any],
    critical_condition: bool = False,
    critical_reason: str | None = None,
    high_reason: str | None = None,
    notes: list[str] | None = None,
) -> dict[str, Any]:
    rate = (affected_count / scope_count) if scope_count else 0.0
    if critical_condition:
        severity = "CRITICAL"
        severity_reason = critical_reason or "A documented critical condition was triggered."
    elif affected_count > 0 and rate >= 0.02:
        severity = "HIGH"
        severity_reason = high_reason or f"{rate:.1%} of the incident scope is affected (High threshold: 2% or more)."
    elif affected_count > 0:
        severity = "MEDIUM"
        severity_reason = f"{rate:.1%} of the incident scope is affected (non-zero but below 2%)."
    else:
        severity = "LOW"
        severity_reason = "No affected records were measured by this rule."

    return {
        "incident_id": incident_id,
        "run_id": run_context["run_id"],
        "rule_id": rule_id,
        "severity": severity,
        "status": "DETECTED" if affected_count > 0 else "NO_FINDING",
        "summary": summary,
        "severity_basis": {
            "affected_count": affected_count,
            "scope_count": scope_count,
            "affected_rate_percent": round(rate * 100, 2),
            "severity_reason": severity_reason,
            "policy": {
                "critical": "Failed core pipeline stage, duplicate rate >= 10%, or >= 50% of an incremental batch is late.",
                "high": "At least 2% of the incident scope is affected.",
                "medium": "A non-zero issue affects less than 2% of the scope.",
                "low": "No issue is detected.",
            },
        },
        "metrics": metrics,
        "business_impact": business_impact,
        "run_context": run_context,
        "evidence_refs": sorted(set(evidence_refs)),
        "notes": notes or [],
    }


def detect_incident_01(data_root: Path) -> dict[str, Any]:
    incident_id = "INC-01"
    folder = data_root / "data/scenarios/INC-01_Partial_Load"
    source = read_csv(folder / "source_orders.csv")
    loaded = read_csv(folder / "loaded_partial.csv")
    not_yet_loaded = read_csv(folder / "not_yet_loaded.csv")
    run, refs = _load_run_context(data_root, incident_id)

    source_by_id = {row["order_id"]: row for row in source}
    loaded_ids = {row["order_id"] for row in loaded}
    missing_rows = [row for order_id, row in source_by_id.items() if order_id not in loaded_ids]
    fixture_missing_ids = {row["order_id"] for row in not_yet_loaded}
    measured_missing_ids = {row["order_id"] for row in missing_rows}

    missing_value = sum((order_net_amount(row) for row in missing_rows), ZERO)
    products = unique_products(missing_rows)
    refs.extend([
        "data/scenarios/INC-01_Partial_Load/source_orders.csv",
        "data/scenarios/INC-01_Partial_Load/loaded_partial.csv",
        "data/scenarios/INC-01_Partial_Load/not_yet_loaded.csv",
    ])
    return _make_report(
        incident_id=incident_id,
        rule_id="RULE-INC01-PARTIAL-LOAD",
        summary=f"Partial load detected: {len(loaded_ids)} of {len(source_by_id)} source orders are present in the target; {len(measured_missing_ids)} are unconfirmed.",
        metrics={
            "source_rows": len(source),
            "loaded_rows": len(loaded),
            "unique_loaded_order_ids": len(loaded_ids),
            "missing_order_count": len(measured_missing_ids),
            "fixture_unloaded_rows": len(not_yet_loaded),
            "fixture_matches_detected_missing_set": measured_missing_ids == fixture_missing_ids,
        },
        business_impact={
            "missing_order_count": len(measured_missing_ids),
            "affected_product_count": len(products),
            "affected_product_ids_sample": products[:20],
            "net_order_value_at_risk": money(missing_value),
            "dashboard_metrics_at_risk": ["order count", "gross/net sales", "product sales", "daily revenue"],
        },
        evidence_refs=refs,
        affected_count=len(measured_missing_ids),
        scope_count=len(source_by_id),
        run_context=run,
        critical_condition=(run.get("pipeline_status") == "FAILED" or run.get("failure_stage") == "load"),
        critical_reason=(
            f"The core load stage is {run.get('pipeline_status')} and "
            f"{len(measured_missing_ids)} of {len(source_by_id)} source orders are not confirmed in the target."
        ),
        notes=["The detector compares order_id keys in the source and loaded target; the raw input is not modified.", "The not_yet_loaded.csv fixture is cross-checked but is not treated as the source of truth."],
    )


def detect_incident_02(data_root: Path) -> dict[str, Any]:
    incident_id = "INC-02"
    folder = data_root / "data/scenarios/INC-02_Duplicate_Batch"
    rows = read_csv(folder / "retried_batch.csv")
    metadata = read_json(folder / "batch_metadata.json")
    run, refs = _load_run_context(data_root, incident_id)

    groups = duplicate_groups(rows, "order_id")
    excess_rows = [row for key, group in groups.items() for row in group[1:]]
    duplicate_rows = sum(len(group) - 1 for group in groups.values())
    unique_order_ids = len({row.get("order_id", "").strip() for row in rows if row.get("order_id", "").strip()})
    duplicate_rate = duplicate_rows / len(rows) if rows else 0.0
    products = unique_products(excess_rows)
    duplicate_value = sum((order_net_amount(row) for row in excess_rows), ZERO)
    refs.append("data/scenarios/INC-02_Duplicate_Batch/retried_batch.csv")
    refs.append("data/scenarios/INC-02_Duplicate_Batch/batch_metadata.json")

    return _make_report(
        incident_id=incident_id,
        rule_id="RULE-INC02-DUPLICATE-ORDER-KEY",
        summary=f"Duplicate batch detected: {len(rows)} rows contain {unique_order_ids} unique order_id values and {duplicate_rows} excess duplicate rows.",
        metrics={
            "input_rows": len(rows),
            "unique_order_ids": unique_order_ids,
            "duplicate_order_count": duplicate_rows,
            "duplicate_key_count": len(groups),
            "duplicate_rate_percent": round(duplicate_rate * 100, 2),
            "batch_id": metadata.get("batch_id"),
            "attempts": metadata.get("attempts"),
            "business_key": metadata.get("business_key", ["order_id"]),
            "duplicate_order_id_sample": sorted(groups)[:20],
        },
        business_impact={
            "duplicate_order_count": duplicate_rows,
            "affected_product_count": len(products),
            "affected_product_ids_sample": products[:20],
            "duplicate_net_order_value_exposure": money(duplicate_value),
            "dashboard_metrics_at_risk": ["order count", "gross/net sales", "product sales", "average order value"],
        },
        evidence_refs=refs,
        affected_count=duplicate_rows,
        scope_count=len(rows),
        run_context=run,
        critical_condition=duplicate_rate >= 0.10,
        critical_reason=f"{duplicate_rate:.1%} of rows are excess duplicates, above the documented 10% critical threshold.",
        notes=["Duplicate count means excess rows beyond the first row for each order_id.", "The metadata indicates that this batch was attempted twice after a simulated timeout."],
    )


def detect_incident_03(data_root: Path) -> dict[str, Any]:
    incident_id = "INC-03"
    folder = data_root / "data/scenarios/INC-03_Payment_Mismatch"
    orders = read_csv(folder / "orders_batch.csv")
    payments = read_csv(folder / "payments_batch.csv")
    run, refs = _load_run_context(data_root, incident_id)

    # Per the shared integration contract, all order rows in this fixture are
    # considered expected paid orders. Pending payment rows do not count as paid.
    expected_amount_by_order = {row["order_id"]: order_net_amount(row) for row in orders}
    successful_by_order: dict[str, list[dict[str, str]]] = defaultdict(list)
    successful_payments = [row for row in payments if row.get("payment_status", "").strip().upper() == "SUCCESS"]
    for row in successful_payments:
        successful_by_order[row.get("order_id", "").strip()].append(row)

    expected_order_ids = set(expected_amount_by_order)
    successful_order_ids = set(successful_by_order)
    missing_refs = sorted(expected_order_ids - successful_order_ids)
    duplicate_groups_by_order = {key: values for key, values in successful_by_order.items() if len(values) > 1}
    duplicate_rows = sum(len(values) - 1 for values in duplicate_groups_by_order.values())

    config = _load_pipeline_config(data_root)
    tolerance = decimal_value(
        config.get("expected_thresholds", {}).get("max_payment_amount_variance", CENT)
    )
    mismatches: list[dict[str, Any]] = []
    for order_id, payment_rows in successful_by_order.items():
        if order_id not in expected_amount_by_order:
            continue
        # Contract: compare first successful row per order; duplicates are reported separately.
        actual = decimal_value(payment_rows[0].get("amount"))
        expected = expected_amount_by_order[order_id]
        difference = (actual - expected).quantize(CENT, rounding=ROUND_HALF_UP)
        if abs(difference) > tolerance:
            mismatches.append({"order_id": order_id, "difference": difference})

    expected_total = sum(expected_amount_by_order.values(), ZERO).quantize(CENT)
    successful_total = sum((decimal_value(row.get("amount")) for row in successful_payments), ZERO).quantize(CENT)
    net_variance = (successful_total - expected_total).quantize(CENT)
    matched_mismatch_delta = sum((item["difference"] for item in mismatches), ZERO).quantize(CENT)
    affected_order_ids = set(missing_refs) | set(duplicate_groups_by_order) | {item["order_id"] for item in mismatches}
    order_by_id = {row["order_id"]: row for row in orders}
    affected_orders = [order_by_id[key] for key in sorted(affected_order_ids) if key in order_by_id]
    products = unique_products(affected_orders)

    refs.extend([
        "data/scenarios/INC-03_Payment_Mismatch/orders_batch.csv",
        "data/scenarios/INC-03_Payment_Mismatch/payments_batch.csv",
    ])
    return _make_report(
        incident_id=incident_id,
        rule_id="RULE-INC03-PAYMENT-RECONCILIATION",
        summary=f"Payment reconciliation failed: {len(missing_refs)} paid orders lack a successful payment, {duplicate_rows} excess successful payment rows exist, and {len(mismatches)} order amounts differ.",
        metrics={
            "paid_orders": len(expected_order_ids),
            "payment_rows_total": len(payments),
            "successful_payment_rows": len(successful_payments),
            "successful_unique_order_refs": len(successful_order_ids),
            "missing_successful_payment_refs": len(missing_refs),
            "missing_order_id_sample": missing_refs[:20],
            "duplicate_successful_payment_rows": duplicate_rows,
            "duplicate_payment_order_refs": sorted(duplicate_groups_by_order)[:20],
            "mismatched_amount_refs": len(mismatches),
            "mismatched_order_ids": [item["order_id"] for item in mismatches],
            "matched_order_amount_difference": money(matched_mismatch_delta),
            "expected_paid_amount_total": money(expected_total),
            "successful_payment_amount_total_including_duplicates": money(successful_total),
            "payment_amount_difference_successful_minus_expected": money(net_variance),
            "orphan_successful_payment_refs": sorted(successful_order_ids - expected_order_ids),
        },
        business_impact={
            "missing_payment_order_count": len(missing_refs),
            "duplicate_successful_payment_rows": duplicate_rows,
            "mismatched_payment_order_count": len(mismatches),
            "payment_amount_difference": money(net_variance),
            "affected_product_count": len(products),
            "affected_product_ids_sample": products[:20],
            "dashboard_metrics_at_risk": ["paid order count", "collected revenue", "payment success rate", "revenue reconciliation"],
        },
        evidence_refs=refs,
        affected_count=len(affected_order_ids),
        scope_count=len(expected_order_ids),
        run_context=run,
        notes=[
            "All 500 orders in this incident fixture are treated as expected paid orders, as specified by the incident scenario.",
            "Only SUCCESS payments satisfy an order's payment reference; PENDING payments do not.",
            "For an order with multiple successful payment rows, the first row is used for amount matching and excess rows are counted separately.",
            "payment_amount_difference_successful_minus_expected includes all successful payment rows, including duplicates; matched_order_amount_difference isolates the five first-row amount mismatches.",
        ],
    )


def detect_incident_04(data_root: Path) -> dict[str, Any]:
    incident_id = "INC-04"
    config = _load_pipeline_config(data_root)
    schema_contract_rel = config["source_paths"]["schema_contract"]
    folder = data_root / "data/scenarios/INC-04_Schema_Drift"
    actual_schema = read_json(folder / "source_schema.json")
    schema_contract = read_json(data_root / schema_contract_rel)
    orders_contract = schema_contract.get("tables", {}).get("orders_batch.csv", {})
    drift_csv = folder / "source_schema_drift.csv"
    drift_rows = read_csv(drift_csv)
    run, refs = _load_run_context(data_root, incident_id)

    try:
        drift_check = m1_inspect_schema(drift_csv, orders_contract, declared=actual_schema)
    except (OSError, ValueError) as exc:
        raise DataInputError(f"Member 1 schema inspection failed for {drift_csv}: {exc}") from exc

    expected_columns = orders_contract.get("columns", {})
    actual_columns = actual_schema.get("columns", {})
    missing = drift_check["missing_fields"]
    added = drift_check["added_fields"]
    type_changes = {
        column: drift_check["type_changed_fields"][column]
        for column in sorted(drift_check["type_changed_fields"])
    }
    order_date_renamed = "order_date" in missing and "order_timestamp" in added
    products = unique_products(drift_rows)
    refs.extend([
        f"{schema_contract_rel}#tables.orders_batch.csv",
        "data/scenarios/INC-04_Schema_Drift/source_schema.json",
        "data/scenarios/INC-04_Schema_Drift/source_schema_drift.csv",
    ])
    issue_count = len(missing) + len(added) + len(type_changes)

    return _make_report(
        incident_id=incident_id,
        rule_id="RULE-INC04-SCHEMA-CONTRACT-DRIFT",
        summary=f"Schema contract mismatch: {len(missing)} expected field(s) are missing, {len(added)} source field(s) are added, and {len(type_changes)} field type(s) changed.",
        metrics={
            "expected_columns_count": len(expected_columns),
            "actual_columns_count": len(actual_columns),
            "missing_expected_fields": missing,
            "added_source_fields": added,
            "type_changed_fields": type_changes,
            "possible_rename_detected": order_date_renamed,
            "schema_affected_rows": len(drift_rows),
            "schema_issue_count": issue_count,
            "member1_schema_check": {
                "compatible": drift_check["compatible"],
                "invalid_values": drift_check["invalid_values"],
                "duplicate_key_rows": drift_check["duplicate_key_rows"],
            },
        },
        business_impact={
            "rejected_order_count": len(drift_rows) if issue_count else 0,
            "affected_product_count": len(products),
            "affected_product_ids_sample": products[:20],
            "dashboard_metrics_at_risk": ["order count", "order date trends", "daily revenue", "quantity-based metrics"],
        },
        evidence_refs=refs,
        affected_count=len(drift_rows) if issue_count else 0,
        scope_count=len(drift_rows),
        run_context=run,
        critical_condition=bool(issue_count) and (run.get("pipeline_status") == "FAILED" or run.get("failure_stage") == "schema_validate"),
        critical_reason="The schema-validation stage failed, blocking all 500 records from downstream transformation and loading.",
        notes=["A field rename is reported as a missing expected field plus an added source field; the detector does not assume the mapping is safe.", "A compatibility mapping or type conversion must be approved and validated before replay."],
    )


def detect_incident_05(data_root: Path) -> dict[str, Any]:
    incident_id = "INC-05"
    folder = data_root / "data/scenarios/INC-05_Late_Arrivals"
    rows = read_csv(folder / "late_arrivals.csv")
    watermark = read_json(folder / "watermark.json")
    run, refs = _load_run_context(data_root, incident_id)

    config = _load_pipeline_config(data_root)
    watermark_field = watermark.get("watermark_field") or config.get("watermark_field") or "order_date"
    last_watermark = parse_datetime(watermark["last_successful_watermark"])
    arrival_cutoff = parse_datetime(watermark.get("arrival_cutoff", watermark["last_successful_watermark"]))
    late_rows = []
    event_before_watermark_count = 0
    arrival_after_cutoff_count = 0
    for row in rows:
        event_time = parse_datetime(row[watermark_field])
        arrival_time = parse_datetime(row["arrival_timestamp"])
        event_is_before = event_time < last_watermark
        arrival_is_after = arrival_time > arrival_cutoff
        event_before_watermark_count += int(event_is_before)
        arrival_after_cutoff_count += int(arrival_is_after)
        if event_is_before and arrival_is_after:
            late_rows.append(row)
    products = unique_products(late_rows)
    late_rate = len(late_rows) / len(rows) if rows else 0.0
    late_value = sum((order_net_amount(row) for row in late_rows), ZERO)
    refs.extend([
        "data/scenarios/INC-05_Late_Arrivals/late_arrivals.csv",
        "data/scenarios/INC-05_Late_Arrivals/watermark.json",
    ])

    return _make_report(
        incident_id=incident_id,
        rule_id="RULE-INC05-LATE-ARRIVAL-WATERMARK",
        summary=f"Late-arriving data detected: {len(late_rows)} of {len(rows)} arriving records have event dates before the last successful watermark.",
        metrics={
            "input_arrival_records": len(rows),
            "late_arrival_records": len(late_rows),
            "event_dates_before_watermark": event_before_watermark_count,
            "arrival_after_cutoff": arrival_after_cutoff_count,
            "arrival_after_watermark": arrival_after_cutoff_count,  # backwards-compatible team field name
            "last_successful_watermark": watermark["last_successful_watermark"],
            "arrival_cutoff": watermark.get("arrival_cutoff"),
            "late_order_id_sample": [row.get("order_id") for row in late_rows[:20]],
            "late_arrival_rate_percent": round(late_rate * 100, 2),
        },
        business_impact={
            "delayed_record_count": len(late_rows),
            "affected_product_count": len(products),
            "affected_product_ids_sample": products[:20],
            "late_order_net_value": money(late_value),
            "dashboard_metrics_at_risk": ["historical order count", "daily revenue by event date", "product sales by day", "historical trend metrics"],
        },
        evidence_refs=refs,
        affected_count=len(late_rows),
        scope_count=len(rows),
        run_context=run,
        critical_condition=(late_rate >= 0.50 and len(late_rows) > 0),
        critical_reason=f"{late_rate:.1%} of the incremental arrival batch is late relative to the watermark (Critical threshold: 50%).",
        notes=["A record is counted as late only when its event date is earlier than the last successful watermark AND its arrival timestamp is later than the arrival cutoff.", "The detector identifies candidates; it does not advance the watermark or publish a backfill."],
    )


def detect_incident_06(data_root: Path) -> dict[str, Any]:
    incident_id = "INC-06"
    folder = data_root / "data/scenarios/INC-06_Quality_Breach"
    rows = read_csv(folder / "orders_with_quality_breach.csv")
    threshold_config = read_json(folder / "quality_thresholds.json")
    run, refs = _load_run_context(data_root, incident_id)

    invalid_dates: set[str] = set()
    missing_customers: set[str] = set()
    missing_products: set[str] = set()
    negative_quantities: set[str] = set()
    row_by_id: dict[str, dict[str, str]] = {}

    for index, row in enumerate(rows, start=1):
        order_id = row.get("order_id", "").strip() or f"ROW-{index}"
        row_by_id[order_id] = row
        if not is_valid_iso_date(row.get("order_date", "")):
            invalid_dates.add(order_id)
        if not row.get("customer_id", "").strip():
            missing_customers.add(order_id)
        if not row.get("product_id", "").strip():
            missing_products.add(order_id)
        try:
            if decimal_value(row.get("quantity")) < ZERO:
                negative_quantities.add(order_id)
        except DataInputError:
            # Malformed quantity is not silently counted as negative; the input
            # issue remains visible in the source file and other checks continue.
            pass

    invalid_ids = invalid_dates | missing_customers | missing_products | negative_quantities
    valid_count = len(rows) - len(invalid_ids)
    invalid_rows = [row_by_id[key] for key in sorted(invalid_ids)]
    products = unique_products(invalid_rows)
    invalid_net_value = ZERO
    for row in invalid_rows:
        try:
            invalid_net_value += order_net_amount(row)
        except DataInputError:
            pass
    invalid_net_value = invalid_net_value.quantize(CENT, rounding=ROUND_HALF_UP)

    config = _load_pipeline_config(data_root)
    cfg_thresholds = config.get("expected_thresholds", {})
    scenario_thresholds = {
        key: int(value) for key, value in threshold_config.items() if key.startswith("max_")
    }
    thresholds = {
        "max_invalid_order_dates": int(scenario_thresholds.get("max_invalid_order_dates", cfg_thresholds.get("max_invalid_order_dates", 0))),
        "max_missing_customer_keys": int(scenario_thresholds.get("max_missing_customer_keys", cfg_thresholds.get("max_missing_foreign_keys", 0))),
        "max_missing_product_keys": int(scenario_thresholds.get("max_missing_product_keys", cfg_thresholds.get("max_missing_foreign_keys", 0))),
        "max_negative_quantities": int(scenario_thresholds.get("max_negative_quantities", cfg_thresholds.get("max_negative_quantities", 0))),
    }
    failures = {
        "invalid_order_dates": len(invalid_dates),
        "missing_customer_keys": len(missing_customers),
        "missing_product_keys": len(missing_products),
        "negative_quantities": len(negative_quantities),
    }
    threshold_breaches = {
        key: {"actual": count, "allowed": thresholds.get(f"max_{key}", 0)}
        for key, count in failures.items()
        if count > thresholds.get(f"max_{key}", 0)
    }
    refs.append("data/scenarios/INC-06_Quality_Breach/orders_with_quality_breach.csv")
    refs.append("data/scenarios/INC-06_Quality_Breach/quality_thresholds.json")

    return _make_report(
        incident_id=incident_id,
        rule_id="RULE-INC06-DATA-QUALITY-THRESHOLD",
        summary=f"Data-quality threshold breach: {len(invalid_ids)} unique rows are invalid; {valid_count} rows pass the four configured checks.",
        metrics={
            "input_rows": len(rows),
            "invalid_rows_total": len(invalid_ids),
            "valid_rows": valid_count,
            "invalid_order_dates": failures["invalid_order_dates"],
            "missing_customer_keys": failures["missing_customer_keys"],
            "missing_product_keys": failures["missing_product_keys"],
            "negative_quantities": failures["negative_quantities"],
            "threshold_breaches": threshold_breaches,
            "invalid_order_id_sample": sorted(invalid_ids)[:20],
        },
        business_impact={
            "invalid_order_count": len(invalid_ids),
            "affected_product_count": len(products),
            "affected_product_ids_sample": products[:20],
            "invalid_rows_net_value_reference": money(invalid_net_value),
            "dashboard_metrics_at_risk": ["valid order count", "daily revenue", "product sales", "quantity and inventory analytics"],
        },
        evidence_refs=refs,
        affected_count=len(invalid_ids),
        scope_count=len(rows),
        run_context=run,
        notes=[
            "The four defect groups are counted by distinct order_id; the dataset design makes them non-overlapping.",
            "Missing customer/product keys means blank key values in this dataset. No customer or product master table is supplied to test referential existence.",
            "The invalid_rows_net_value_reference is informational only; invalid rows should be quarantined, not included in trusted financial totals.",
        ],
    )


DETECTORS = {
    "INC-01": detect_incident_01,
    "INC-02": detect_incident_02,
    "INC-03": detect_incident_03,
    "INC-04": detect_incident_04,
    "INC-05": detect_incident_05,
    "INC-06": detect_incident_06,
}


def analyze_all(data_root: Path) -> list[dict[str, Any]]:
    """Run all six deterministic rules and return reports in incident order."""
    root = data_root.resolve()
    return [DETECTORS[incident_id](root) for incident_id in DETECTORS]


def analyze_one(data_root: Path, incident_id: str) -> dict[str, Any]:
    """Run one incident detector."""
    if incident_id not in DETECTORS:
        allowed = ", ".join(DETECTORS)
        raise ValueError(f"Unknown incident {incident_id!r}. Choose one of: {allowed}")
    return DETECTORS[incident_id](data_root.resolve())


def write_reports(reports: list[dict[str, Any]], output_dir: Path) -> None:
    """Write machine-readable JSON and spreadsheet-friendly CSV outputs."""
    output_dir.mkdir(parents=True, exist_ok=True)
    incidents_dir = output_dir / "incidents"
    incidents_dir.mkdir(parents=True, exist_ok=True)

    json_path = output_dir / "incident_results.json"
    json_path.write_text(json.dumps(reports, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    for report in reports:
        path = incidents_dir / f"{report['incident_id']}.json"
        path.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    summary_path = output_dir / "incident_summary.csv"
    columns = [
        "incident_id", "run_id", "rule_id", "severity", "status", "summary",
        "affected_count", "scope_count", "affected_rate_percent", "severity_reason",
    ]
    with summary_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        for report in reports:
            basis = report["severity_basis"]
            writer.writerow({
                "incident_id": report["incident_id"],
                "run_id": report["run_id"],
                "rule_id": report["rule_id"],
                "severity": report["severity"],
                "status": report["status"],
                "summary": report["summary"],
                "affected_count": basis["affected_count"],
                "scope_count": basis["scope_count"],
                "affected_rate_percent": basis["affected_rate_percent"],
                "severity_reason": basis["severity_reason"],
            })

    metrics_path = output_dir / "incident_metrics.json"
    metrics = {
        report["incident_id"]: {
            "metrics": report["metrics"],
            "business_impact": report["business_impact"],
            "severity_basis": report["severity_basis"],
        }
        for report in reports
    }
    metrics_path.write_text(json.dumps(metrics, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
