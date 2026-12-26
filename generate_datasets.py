#!/usr/bin/env python3
"""Generate the shared synthetic dataset pack for Day 06 hackathon.

All records are synthetic. Fixed seed makes outputs reproducible.
"""
from __future__ import annotations
import csv, json, random, shutil, hashlib
from datetime import datetime, timedelta, timezone
from pathlib import Path

SEED = 606
random.seed(SEED)
ROOT = Path(__file__).resolve().parent / "Day06_Shared_Data_Pack"
if ROOT.exists():
    shutil.rmtree(ROOT)

for p in [
    "data/raw", "data/scenarios/INC-01_Partial_Load", "data/scenarios/INC-02_Duplicate_Batch",
    "data/scenarios/INC-03_Payment_Mismatch", "data/scenarios/INC-04_Schema_Drift",
    "data/scenarios/INC-05_Late_Arrivals", "data/scenarios/INC-06_Quality_Breach",
    "config", "contracts", "tests/oracles", "reports"
]:
    (ROOT / p).mkdir(parents=True, exist_ok=True)


def write_csv(path: Path, rows: list[dict], fieldnames: list[str] | None = None):
    path.parent.mkdir(parents=True, exist_ok=True)
    if fieldnames is None:
        fieldnames = list(rows[0].keys()) if rows else []
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        w.writerows(rows)


def write_json(path: Path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def money(x):
    return round(float(x) + 1e-9, 2)

# Shared, clean baseline order dataset: 500 unique orders.
orders = []
for i in range(1, 501):
    qty = random.randint(1, 5)
    unit = money(random.uniform(12, 240))
    subtotal = qty * unit
    discount = money(random.uniform(0, min(subtotal * 0.18, 35)))
    order_date = (datetime(2026, 12, 20) + timedelta(days=random.randint(0, 6))).date().isoformat()
    orders.append({
        "order_id": f"ORD{i:04d}",
        "customer_id": f"CUST{random.randint(1, 120):04d}",
        "product_id": f"PROD{random.randint(1, 80):03d}",
        "order_date": order_date,
        "quantity": qty,
        "unit_price": f"{unit:.2f}",
        "discount": f"{discount:.2f}",
        "source_system": random.choice(["WEB", "MOBILE", "STORE", "PARTNER"]),
    })

orders_by_id = {r["order_id"]: r for r in orders}
order_net = {r["order_id"]: money(int(r["quantity"]) * float(r["unit_price"]) - float(r["discount"])) for r in orders}

# Shared clean payments baseline: 500 successful, unique and reconciled.
payments = []
for i, order in enumerate(orders, start=1):
    payments.append({
        "payment_id": f"PAY{i:05d}",
        "order_id": order["order_id"],
        "amount": f"{order_net[order['order_id']]:.2f}",
        "payment_status": "SUCCESS",
        "payment_time": f"2026-12-{20 + (i % 7):02d}T{(8 + i % 10):02d}:{(i * 7) % 60:02d}:00Z",
    })

# Inventory snapshot for all products.
inventory = []
for i in range(1, 81):
    inventory.append({
        "product_id": f"PROD{i:03d}",
        "snapshot_date": "2026-12-26",
        "available_quantity": random.randint(0, 900),
        "warehouse_id": f"WH{random.randint(1, 5):02d}",
    })

# Six pipeline runs, one per required incident scenario.
run_specs = [
    ("RUN-INC-01", "orders_daily", "FAILED", 500, 500, 0, 320),
    ("RUN-INC-02", "orders_daily_retry", "WARNING", 500, 1000, 0, 1000),
    ("RUN-INC-03", "payments_reconcile", "WARNING", 500, 500, 0, 500),
    ("RUN-INC-04", "orders_ingestion", "FAILED", 500, 0, 500, 0),
    ("RUN-INC-05", "orders_incremental", "WARNING", 20, 20, 0, 20),
    ("RUN-INC-06", "orders_quality", "WARNING", 500, 500, 30, 470),
]
pipeline_runs = []
for idx, (rid, name, status, src, proc, rej, loaded) in enumerate(run_specs, start=1):
    start = datetime(2026, 12, 26, 5, 0, tzinfo=timezone.utc) + timedelta(minutes=idx * 11)
    end = start + timedelta(minutes=5 + idx * 2)
    pipeline_runs.append({
        "run_id": rid, "pipeline_name": name,
        "start_time": start.isoformat().replace("+00:00", "Z"),
        "end_time": end.isoformat().replace("+00:00", "Z"),
        "status": status, "source_count": src, "processed_count": proc,
        "rejected_count": rej, "loaded_count": loaded,
    })

# Task metrics: three/four stages per run. The row counts deliberately show evidence.
tasks = []
def add_tasks(rid, specs):
    for j, (name, status, duration, read, written) in enumerate(specs, start=1):
        tasks.append({"run_id": rid, "task_id": f"{rid}-T{j:02d}", "task_name": name,
                      "task_status": status, "duration_seconds": duration,
                      "rows_read": read, "rows_written": written})
add_tasks("RUN-INC-01", [("extract", "SUCCESS", 35, 500, 500), ("transform", "SUCCESS", 52, 500, 500), ("validate", "SUCCESS", 12, 500, 500), ("load", "FAILED", 68, 500, 320)])
add_tasks("RUN-INC-02", [("extract", "SUCCESS", 32, 500, 500), ("transform", "SUCCESS", 49, 500, 500), ("retry", "WARNING", 75, 500, 500), ("load", "SUCCESS", 61, 1000, 1000)])
add_tasks("RUN-INC-03", [("extract_orders", "SUCCESS", 40, 500, 500), ("extract_payments", "SUCCESS", 36, 510, 510), ("reconcile", "WARNING", 24, 500, 470)])
add_tasks("RUN-INC-04", [("extract", "SUCCESS", 28, 500, 500), ("schema_validate", "FAILED", 8, 500, 0), ("transform", "SKIPPED", 0, 0, 0), ("load", "SKIPPED", 0, 0, 0)])
add_tasks("RUN-INC-05", [("extract_incremental", "SUCCESS", 16, 20, 20), ("watermark_check", "WARNING", 5, 20, 20), ("load_incremental", "SUCCESS", 21, 20, 20)])
add_tasks("RUN-INC-06", [("extract", "SUCCESS", 35, 500, 500), ("transform", "SUCCESS", 47, 500, 500), ("quality_check", "WARNING", 13, 500, 470), ("load_valid_rows", "SUCCESS", 42, 470, 470)])

# Evidence logs for all six incidents.
logs = [
    {"timestamp":"2026-12-26T05:16:20Z","run_id":"RUN-INC-01","stage":"load","severity":"ERROR","error_code":"LOAD_PARTIAL_180","message":"Target load stopped after 320 of 500 source rows; 180 rows remain unconfirmed."},
    {"timestamp":"2026-12-26T05:27:10Z","run_id":"RUN-INC-02","stage":"retry","severity":"WARNING","error_code":"RETRY_AFTER_TIMEOUT","message":"Batch BATCH-20261226-02 was submitted again after timeout; target contains repeated order keys."},
    {"timestamp":"2026-12-26T05:39:45Z","run_id":"RUN-INC-03","stage":"reconcile","severity":"ERROR","error_code":"PAYMENT_RECON_MISMATCH","message":"500 paid orders compared with successful payment references; missing, duplicate and amount-mismatch candidates found."},
    {"timestamp":"2026-12-26T05:51:03Z","run_id":"RUN-INC-04","stage":"schema_validate","severity":"ERROR","error_code":"SCHEMA_DRIFT_02","message":"Expected order_date field is absent; source field order_timestamp detected. quantity arrived as string instead of integer."},
    {"timestamp":"2026-12-26T06:02:18Z","run_id":"RUN-INC-05","stage":"watermark_check","severity":"WARNING","error_code":"LATE_ARRIVAL_20","message":"20 arriving records have event dates earlier than the last successful watermark."},
    {"timestamp":"2026-12-26T06:13:40Z","run_id":"RUN-INC-06","stage":"quality_check","severity":"WARNING","error_code":"QUALITY_THRESHOLD_BREACH","message":"Quality thresholds exceeded for invalid dates, missing foreign keys and negative quantities; valid rows isolated from invalid rows."},
]

quality = [
    {"run_id":"RUN-INC-01","rule_name":"source_to_target_count_match","checked_count":500,"failed_count":180,"status":"FAIL"},
    {"run_id":"RUN-INC-02","rule_name":"unique_order_id","checked_count":1000,"failed_count":500,"status":"FAIL"},
    {"run_id":"RUN-INC-03","rule_name":"successful_payment_reference_coverage","checked_count":500,"failed_count":30,"status":"FAIL"},
    {"run_id":"RUN-INC-03","rule_name":"duplicate_successful_payment_reference","checked_count":480,"failed_count":10,"status":"FAIL"},
    {"run_id":"RUN-INC-03","rule_name":"payment_amount_match","checked_count":470,"failed_count":5,"status":"FAIL"},
    {"run_id":"RUN-INC-04","rule_name":"schema_contract_match","checked_count":8,"failed_count":2,"status":"FAIL"},
    {"run_id":"RUN-INC-05","rule_name":"watermark_no_late_arrivals","checked_count":20,"failed_count":20,"status":"FAIL"},
    {"run_id":"RUN-INC-06","rule_name":"valid_order_date","checked_count":500,"failed_count":10,"status":"FAIL"},
    {"run_id":"RUN-INC-06","rule_name":"customer_foreign_key_present","checked_count":500,"failed_count":8,"status":"FAIL"},
    {"run_id":"RUN-INC-06","rule_name":"product_foreign_key_present","checked_count":500,"failed_count":7,"status":"FAIL"},
    {"run_id":"RUN-INC-06","rule_name":"quantity_non_negative","checked_count":500,"failed_count":5,"status":"FAIL"},
]

# Write the eight required shared input files.
raw = ROOT / "data/raw"
write_csv(raw / "orders_batch.csv", orders)
write_csv(raw / "payments_batch.csv", payments)
write_csv(raw / "inventory_snapshot.csv", inventory)
write_csv(raw / "pipeline_runs.csv", pipeline_runs)
write_csv(raw / "pipeline_tasks.csv", tasks)
write_csv(raw / "pipeline_logs.csv", logs)
write_csv(raw / "data_quality_results.csv", quality)

# Schema contract, covering all core files and expected data types.
schema_contract = {
  "contract_version":"1.0",
  "description":"Expected source schema for the Day 06 synthetic pipeline inputs.",
  "tables":{
    "orders_batch.csv":{"columns":{"order_id":"string","customer_id":"string","product_id":"string","order_date":"date","quantity":"integer","unit_price":"decimal(10,2)","discount":"decimal(10,2)","source_system":"string"},"primary_key":["order_id"]},
    "payments_batch.csv":{"columns":{"payment_id":"string","order_id":"string","amount":"decimal(10,2)","payment_status":"string","payment_time":"timestamp"},"primary_key":["payment_id"]},
    "inventory_snapshot.csv":{"columns":{"product_id":"string","snapshot_date":"date","available_quantity":"integer","warehouse_id":"string"},"primary_key":["product_id","snapshot_date","warehouse_id"]}
  }
}
write_json(ROOT / "config/schema_contract.json", schema_contract)

pipeline_config = {
  "project":"Day 06 - AI-Powered Autonomous Data Pipeline Recovery & Reliability Platform",
  "dataset_version":"1.0.0",
  "random_seed":SEED,
  "source_paths":{
    "pipeline_runs":"data/raw/pipeline_runs.csv","pipeline_tasks":"data/raw/pipeline_tasks.csv",
    "pipeline_logs":"data/raw/pipeline_logs.csv","orders":"data/raw/orders_batch.csv",
    "payments":"data/raw/payments_batch.csv","inventory":"data/raw/inventory_snapshot.csv",
    "data_quality":"data/raw/data_quality_results.csv","schema_contract":"config/schema_contract.json"
  },
  "expected_thresholds":{
    "max_reject_rate":0.02,"max_duplicate_order_ids":0,"max_missing_payment_refs":0,
    "max_payment_amount_variance":0.01,"max_late_arrival_records":0,"max_invalid_order_dates":0,
    "max_missing_foreign_keys":0,"max_negative_quantities":0
  },
  "retry_limit":3,
  "watermark_field":"order_date",
  "allowed_recovery_operations":[
    "quarantine_invalid_rows","deduplicate_staging_by_order_id",
    "replay_batch_to_temporary_target","backfill_late_records_to_staging",
    "reconcile_payment_references"
  ],
  "safety":{"raw_files_read_only":True,"write_recovery_to_separate_location":True,"human_approval_required_for_state_changes":True,"ai_must_not_execute_sql_or_shell":True}
}
write_json(ROOT / "config/pipeline_config.json", pipeline_config)

# Shared module contracts so all five members emit/consume the same incident and recovery structures.
incident_schema = {
  "$schema":"https://json-schema.org/draft/2020-12/schema",
  "$id":"https://example.local/day06/incident-report.schema.json",
  "title":"Day 06 Incident Report", "type":"object",
  "required":["incident_id","summary","evidence_refs","likely_cause","recommended_actions","risks","confidence"],
  "properties":{
    "incident_id":{"type":"string","pattern":"^INC-0[1-6]$"},
    "summary":{"type":"string"},
    "evidence_refs":{"type":"array","items":{"type":"string"}},
    "likely_cause":{"type":"string"},
    "recommended_actions":{"type":"array","items":{"type":"string"}},
    "risks":{"type":"array","items":{"type":"string"}},
    "confidence":{"type":"string","enum":["LOW","MEDIUM","HIGH"]},
    "hypothesis_label":{"type":"string","default":"AI-generated hypothesis; verify against deterministic evidence."}
  },
  "additionalProperties":False
}
recovery_schema = {
  "$schema":"https://json-schema.org/draft/2020-12/schema",
  "$id":"https://example.local/day06/recovery-action.schema.json",
  "title":"Day 06 Recovery Action", "type":"object",
  "required":["action_id","incident_id","purpose","preconditions","expected_result","risk","rollback_or_containment","requires_human_approval"],
  "properties":{
    "action_id":{"type":"string"}, "incident_id":{"type":"string","pattern":"^INC-0[1-6]$"},
    "purpose":{"type":"string"}, "preconditions":{"type":"array","items":{"type":"string"}},
    "expected_result":{"type":"string"}, "risk":{"type":"string"},
    "rollback_or_containment":{"type":"string"}, "requires_human_approval":{"type":"boolean"},
    "action_status":{"type":"string","enum":["PROPOSED","APPROVED","REJECTED","EXECUTED","VERIFIED","FAILED"]}
  },
  "additionalProperties":False
}
write_json(ROOT / "contracts/incident_report.schema.json", incident_schema)
write_json(ROOT / "contracts/recovery_action.schema.json", recovery_schema)
(ROOT / "contracts/team_integration_contract.md").write_text("""# Shared module integration contract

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
""", encoding="utf-8")

# INC-01: partial load with 500 source and 320 loaded rows.
s1 = ROOT / "data/scenarios/INC-01_Partial_Load"
write_csv(s1 / "source_orders.csv", orders)
write_csv(s1 / "loaded_partial.csv", orders[:320])
write_csv(s1 / "not_yet_loaded.csv", orders[320:])
write_json(ROOT / "tests/oracles/INC-01_expected.json", {
  "incident_id":"INC-01","source_rows":500,"loaded_rows":320,"unconfirmed_rows":180,
  "expected_status":"FAILED_PARTIAL_LOAD","safe_demo_recovery":"Replay only unconfirmed rows into a temporary target after checking order_id keys.",
  "verification":"Temporary target should contain 500 unique order_id values after controlled replay."
})

# INC-02: same complete batch submitted twice; exact 1,000 rows / 500 unique IDs.
s2 = ROOT / "data/scenarios/INC-02_Duplicate_Batch"
double_batch = [dict(r) for r in orders] + [dict(r) for r in orders]
write_csv(s2 / "retried_batch.csv", double_batch)
write_json(s2 / "batch_metadata.json", {"batch_id":"BATCH-20261226-02","attempts":2,"retry_reason":"Simulated timeout","business_key":["order_id"]})
write_json(ROOT / "tests/oracles/INC-02_expected.json", {
  "incident_id":"INC-02","input_rows":1000,"unique_order_ids":500,"duplicate_rows":500,
  "safe_demo_recovery":"Deduplicate staging rows by order_id, then compare stable row values before loading.",
  "verification":"Second replay must not increase target unique order count beyond 500."
})

# INC-03: 500 paid orders; 470 unique successful refs, 10 extra duplicate success rows,
# 30 pending (therefore missing successful refs), and 5 incorrect amounts.
s3 = ROOT / "data/scenarios/INC-03_Payment_Mismatch"
inc3_orders = [dict(r) for r in orders]
inc3_payments = []
pay_no = 1
for idx, order in enumerate(inc3_orders, start=1):
    oid = order["order_id"]
    if idx <= 470:
        amt = order_net[oid]
        if 461 <= idx <= 465:
            amt = money(amt + 2.50)
        inc3_payments.append({"payment_id":f"MIS-PAY{pay_no:05d}","order_id":oid,"amount":f"{amt:.2f}","payment_status":"SUCCESS","payment_time":"2026-12-26T06:00:00Z"})
        pay_no += 1
    else:
        inc3_payments.append({"payment_id":f"MIS-PAY{pay_no:05d}","order_id":oid,"amount":f"{order_net[oid]:.2f}","payment_status":"PENDING","payment_time":"2026-12-26T06:01:00Z"})
        pay_no += 1
# Duplicate first 10 successful refs with distinct payment ids.
for idx in range(1, 11):
    oid = f"ORD{idx:04d}"
    inc3_payments.append({"payment_id":f"MIS-PAY{pay_no:05d}","order_id":oid,"amount":f"{order_net[oid]:.2f}","payment_status":"SUCCESS","payment_time":"2026-12-26T06:02:00Z"})
    pay_no += 1
write_csv(s3 / "orders_batch.csv", inc3_orders)
write_csv(s3 / "payments_batch.csv", inc3_payments)
# Oracle amounts: all successful payment rows including duplicates.
expected_paid_total = money(sum(order_net.values()))
actual_success_total = money(sum(float(p["amount"]) for p in inc3_payments if p["payment_status"] == "SUCCESS"))
net_variance = money(actual_success_total - expected_paid_total)
write_json(ROOT / "tests/oracles/INC-03_expected.json", {
  "incident_id":"INC-03","paid_orders":500,"payment_rows_total":len(inc3_payments),
  "successful_payment_rows":480,"successful_unique_order_refs":470,"missing_successful_payment_refs":30,
  "duplicate_successful_payment_rows":10,"mismatched_amount_refs":5,
  "matched_unique_amount_variance_for_five_mismatches":12.50,
  "expected_paid_amount_total":expected_paid_total,
  "successful_payment_amount_total_including_duplicates":actual_success_total,
  "net_variance_successful_amounts_minus_expected_paid_amount":net_variance,
  "note":"The 30 orders with PENDING payments have no successful payment reference. Duplicate rows are counted as 10 excess successful rows. The five amount mismatches are each +2.50 when comparing the first successful payment per order."
})

# INC-04: source has renamed order_date -> order_timestamp and quantity as string.
s4 = ROOT / "data/scenarios/INC-04_Schema_Drift"
drift_rows = []
for r in orders:
    d = dict(r)
    d["order_timestamp"] = d.pop("order_date") + "T00:00:00Z"
    d["quantity"] = str(d["quantity"])
    drift_rows.append(d)
write_csv(s4 / "source_schema_drift.csv", drift_rows)
write_json(s4 / "source_schema.json", {
  "columns":{"order_id":"string","customer_id":"string","product_id":"string","order_timestamp":"timestamp","quantity":"string","unit_price":"decimal(10,2)","discount":"decimal(10,2)","source_system":"string"}
})
write_json(ROOT / "tests/oracles/INC-04_expected.json", {
  "incident_id":"INC-04","removed_expected_field":["order_date"],"added_source_field":["order_timestamp"],
  "type_changed_fields":{"quantity":{"expected":"integer","actual":"string"}},
  "expected_decision":"Stop or quarantine incompatible input; map/parse only after an approved compatibility rule."
})

# INC-05: 20 late arriving records; event dates precede watermark but arrival is after it.
s5 = ROOT / "data/scenarios/INC-05_Late_Arrivals"
late_rows = []
for i in range(1, 21):
    qty = random.randint(1, 4)
    unit = money(random.uniform(20, 180))
    subtotal = qty * unit
    discount = money(random.uniform(0, min(20, subtotal * 0.1)))
    event_day = random.choice(["2026-12-22","2026-12-23","2026-12-24","2026-12-25"])
    late_rows.append({
      "order_id":f"LATE{i:04d}","customer_id":f"CUST{random.randint(1,120):04d}",
      "product_id":f"PROD{random.randint(1,80):03d}","order_date":event_day,
      "quantity":qty,"unit_price":f"{unit:.2f}","discount":f"{discount:.2f}",
      "source_system":"PARTNER","arrival_timestamp":"2026-12-26T06:00:00Z"
    })
write_csv(s5 / "late_arrivals.csv", late_rows)
write_json(s5 / "watermark.json", {"watermark_field":"order_date","last_successful_watermark":"2026-12-25T23:59:59Z","arrival_cutoff":"2026-12-26T00:00:00Z"})
write_json(ROOT / "tests/oracles/INC-05_expected.json", {
  "incident_id":"INC-05","late_arrival_records":20,"event_dates_before_watermark":20,
  "arrival_after_watermark":20,"expected_decision":"Controlled backfill into isolated staging, deduplicate by order_id, validate, then request approval before publish."
})

# INC-06: 30 intentionally invalid rows, one defect class per row.
s6 = ROOT / "data/scenarios/INC-06_Quality_Breach"
invalid_rows = []
for i in range(30):
    base = dict(orders[i])
    base["order_id"] = f"BAD{(i+1):04d}"
    if i < 10:
        base["order_date"] = "not-a-date" if i % 2 == 0 else "2026-13-45"
    elif i < 18:
        base["customer_id"] = ""
    elif i < 25:
        base["product_id"] = ""
    else:
        base["quantity"] = -random.randint(1, 5)
    invalid_rows.append(base)
write_csv(s6 / "invalid_orders.csv", invalid_rows)
quality_breach_full = [dict(r) for r in orders[30:]] + [dict(r) for r in invalid_rows]
write_csv(s6 / "orders_with_quality_breach.csv", quality_breach_full)
write_json(s6 / "quality_thresholds.json", {
  "max_invalid_order_dates":0,"max_missing_customer_keys":0,"max_missing_product_keys":0,"max_negative_quantities":0,
  "expected_counts":{"invalid_order_dates":10,"missing_customer_keys":8,"missing_product_keys":7,"negative_quantities":5}
})
write_json(ROOT / "tests/oracles/INC-06_expected.json", {
  "incident_id":"INC-06","input_rows":500,"invalid_rows_total":30,"valid_rows":470,"invalid_order_dates":10,
  "missing_customer_keys":8,"missing_product_keys":7,"negative_quantities":5,
  "expected_decision":"Quarantine invalid rows; keep raw input unchanged; load only validated rows after thresholds and approval checks."
})

# Incident index for team coordination.
index_rows = [
 {"incident_id":"INC-01","scenario_folder":"INC-01_Partial_Load","primary_owner":"Member 1 + Member 2","oracle":"tests/oracles/INC-01_expected.json"},
 {"incident_id":"INC-02","scenario_folder":"INC-02_Duplicate_Batch","primary_owner":"Member 1 + Member 2","oracle":"tests/oracles/INC-02_expected.json"},
 {"incident_id":"INC-03","scenario_folder":"INC-03_Payment_Mismatch","primary_owner":"Member 2","oracle":"tests/oracles/INC-03_expected.json"},
 {"incident_id":"INC-04","scenario_folder":"INC-04_Schema_Drift","primary_owner":"Member 1 + Member 2","oracle":"tests/oracles/INC-04_expected.json"},
 {"incident_id":"INC-05","scenario_folder":"INC-05_Late_Arrivals","primary_owner":"Member 1 + Member 2","oracle":"tests/oracles/INC-05_expected.json"},
 {"incident_id":"INC-06","scenario_folder":"INC-06_Quality_Breach","primary_owner":"Member 2","oracle":"tests/oracles/INC-06_expected.json"},
]
write_csv(ROOT / "data/scenario_index.csv", index_rows)

# Shared data dictionary.
(ROOT / "DATA_DICTIONARY.md").write_text("""# Data dictionary – Day 06 shared dataset\n\nAll data is synthetic and generated with seed `606`. Dates and business names/IDs do not represent real people or transactions.\n\n## Core inputs (`data/raw/`)\n\n| File | Purpose | Key notes |\n|---|---|---|\n| `pipeline_runs.csv` | One row per pipeline execution / incident run | Counts are intentionally configured to represent the six supplied incidents.\n| `pipeline_tasks.csv` | Stage-level task metrics | Includes task status, duration, rows read and written.\n| `pipeline_logs.csv` | Operational evidence | Error codes/messages identify the six scenarios.\n| `orders_batch.csv` | Clean baseline order data | 500 unique `order_id` rows. Net order amount = `quantity * unit_price - discount`.\n| `payments_batch.csv` | Clean baseline payment data | 500 successful payments, one per order, with matching amounts.\n| `inventory_snapshot.csv` | Product inventory snapshot | 80 products across warehouses.\n| `data_quality_results.csv` | Deterministic quality check summaries | Includes failures intentionally associated with the six incident runs.\n\n## Configuration (`config/`)\n\n- `pipeline_config.json`: input paths, thresholds, retry limit, allowed reversible demo operations and safety settings.\n- `schema_contract.json`: expected columns and data types for core business inputs.\n\n## Incident fixtures (`data/scenarios/`)\n\nEach `INC-*` directory contains the specific sample input to reproduce that incident. See `data/scenario_index.csv`. `tests/oracles/` contains expected results for test assertions; do not feed oracle files into the incident detector or AI diagnosis as input evidence.\n\n## Counting conventions\n\n- Duplicate rows = excess rows beyond the first occurrence of a business key.\n- INC-03 missing payment references = paid orders without a successful payment row; pending payments do not count as successful.\n- INC-03 duplicate successful payment rows = excess successful rows for an order reference.\n- INC-03 amount mismatch = compare the first successful payment per order against `quantity * unit_price - discount`. The five deliberately mismatched payments are each 2.50 higher.\n- INC-05 late arrivals = records whose event `order_date` is earlier than the supplied last-successful watermark while their arrival timestamp is after the watermark.\n- INC-06 defect groups are deliberately non-overlapping: 10 invalid dates, 8 missing customer keys, 7 missing product keys, and 5 negative quantities.\n\n## Important\n\nTreat `data/raw/` as read-only. Perform all simulated recovery in a separate staging/recovery directory. Require explicit human approval before any simulated state-changing operation.\n""", encoding="utf-8")

# README with quick start and shared ownership mapping.
(ROOT / "README.md").write_text("""# Day 06 – Shared Synthetic Dataset Pack\n\nThis is the **single common dataset pack** for all five team members working on the AI-Powered Autonomous Data Pipeline Recovery & Reliability Platform. Everyone should download/use the same version and avoid making personal copies with changed schemas.\n\n## Contents\n\n- Eight required input files in `data/raw/` (500 orders and 500 clean baseline payments).\n- `config/pipeline_config.json` and `config/schema_contract.json`.\n- Six isolated incident fixtures in `data/scenarios/`. INC-04 contains a complete 500-row drifted dataset; INC-06 contains both the 500-row mixed input and a 30-row invalid-only extract.\n- Expected test outcomes in `tests/oracles/`. These are test-only expected values, not runtime inputs.\n- `DATA_DICTIONARY.md` and `data/scenario_index.csv`.\n- `generate_datasets.py` to recreate the same data using random seed 606.\n\n## Team usage\n\n| Member | Use these files / areas |\n|---|---|\n| Member 1 – Pipeline & Data | All `data/raw/` inputs; INC-01, INC-02, INC-04, INC-05 fixtures; schema/config.\n| Member 2 – Reliability | All raw inputs; pipeline logs/tasks/quality results; all six scenario fixtures; reconciliation fixtures.\n| Member 3 – AI Diagnosis | Consume incident evidence/metrics produced by Member 2; do not use oracle files as diagnosis evidence.\n| Member 4 – Recovery & UI | Consume incident JSON/results; use scenario inputs and write simulated outputs only to a separate recovery folder.\n| Member 5 – Testing & Audit | Use all scenario fixtures and `tests/oracles/` to assert exact outcomes; test AI-offline mode and approval/audit flows.\n\n## Required input files\n\n`pipeline_runs.csv`, `pipeline_tasks.csv`, `pipeline_logs.csv`, `orders_batch.csv`, `payments_batch.csv`, `inventory_snapshot.csv`, `data_quality_results.csv`, and `pipeline_config.json` are all included (the config is under `config/`). `schema_contract.json` is also included.\n\n## Quick start\n\n1. Extract this ZIP at the root of your project repository.\n2. Keep `data/raw/` unchanged.\n3. Load the baseline inputs from `data/raw/`.\n4. Reproduce an incident by loading the corresponding folder under `data/scenarios/INC-*` instead of mixing incident fixtures into the clean baseline.\n5. Compare detector/recovery results against the relevant `tests/oracles/INC-*_expected.json`.\n6. Store all outputs under your own `data/recovery/`, `reports/`, and `screenshots/` directories.\n\n## Scenario coverage\n\n| Incident | Fixture | Expected issue |\n|---|---|---|\n| INC-01 | `INC-01_Partial_Load` | 500 source rows, 320 loaded, 180 unconfirmed.\n| INC-02 | `INC-02_Duplicate_Batch` | 1,000 rows after retry, 500 unique business keys, 500 excess duplicate rows.\n| INC-03 | `INC-03_Payment_Mismatch` | 500 paid orders, 30 without successful payment, 10 excess successful payment rows, 5 amount mismatches.\n| INC-04 | `INC-04_Schema_Drift` | `order_date` renamed to `order_timestamp`; `quantity` changed from integer to string.\n| INC-05 | `INC-05_Late_Arrivals` | 20 event records earlier than watermark, arriving after it.\n| INC-06 | `INC-06_Quality_Breach` | 30 invalid rows across four non-overlapping quality defects.\n\n## Safety\n\nAll information is synthetic. No production connection is configured. Never allow the AI model to execute SQL, shell commands or recovery operations. Any state-changing simulation must be local, reversible, approval-gated, and written outside `data/raw/`.\n""", encoding="utf-8")

# Copy this generator into the pack for reproducibility.
shutil.copy2(Path(__file__), ROOT / "generate_datasets.py")

# Create a concise summary file.
summary = {
  "dataset_pack":"Day06_Shared_Data_Pack","seed":SEED,"generated_date":"2026-12-26",
  "baseline":{"orders":len(orders),"payments":len(payments),"inventory_products":len(inventory),"pipeline_runs":len(pipeline_runs),"pipeline_tasks":len(tasks),"pipeline_logs":len(logs),"quality_results":len(quality)},
  "incidents":["INC-01","INC-02","INC-03","INC-04","INC-05","INC-06"],
  "files_required_present":True
}
write_json(ROOT / "dataset_summary.json", summary)

# Checksums for every pack file except checksum file itself.
checksums = []
for p in sorted(ROOT.rglob("*")):
    if p.is_file() and p.name != "SHA256SUMS.txt":
        digest = hashlib.sha256(p.read_bytes()).hexdigest()
        checksums.append(f"{digest}  {p.relative_to(ROOT).as_posix()}")
(ROOT / "SHA256SUMS.txt").write_text("\n".join(checksums) + "\n", encoding="utf-8")

print(json.dumps(summary, indent=2))
print("PACK_DIR=" + str(ROOT))
