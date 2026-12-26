"""Four local simulations. Reads raw/scenario files only; writes only to the recovery folder."""
import json
import pandas as pd
import approval_workflow as aw
from incident_adapter import ROOT, read, csv, recovery_dir, invalid_masks
from verification import metrics, verify

BATCH = {"INC-01": "INC-01_Partial_Load", "INC-02": "INC-02_Duplicate_Batch",
         "INC-05": "INC-05_Late_Arrivals", "INC-06": "INC-06_Quality_Breach"}

def _recover(inc):
    out = recovery_dir()
    if inc == "INC-01":
        src, old = read(BATCH[inc], "source_orders.csv"), read(BATCH[inc], "loaded_partial.csv")
        new = pd.concat([old, src[~src.order_id.isin(old.order_id)]])
        checks = {"all_source_keys_present": set(src.order_id) == set(new.order_id), "no_duplicates": new.order_id.is_unique}
    elif inc == "INC-02":
        old = read(BATCH[inc], "retried_batch.csv")
        new = old.drop_duplicates("order_id")
        checks = {"no_duplicates": new.order_id.is_unique, "no_conflicting_rows": len(old.drop_duplicates()) == len(new),
                  "all_keys_kept": set(old.order_id) == set(new.order_id)}
    elif inc == "INC-05":
        old = read(BATCH[inc], "late_arrivals.csv")
        new = old.drop_duplicates("order_id")
        base = csv(ROOT / "data" / "raw" / "orders_batch.csv")
        checks = {"all_late_keys_staged": set(old.order_id) == set(new.order_id), "no_duplicates": new.order_id.is_unique,
                  "not_already_in_baseline": not new.order_id.isin(base.order_id).any(),
                  "rows_valid": metrics(new)["invalid"] == 0}
    else:
        old = read(BATCH[inc], "orders_with_quality_breach.csv")
        bad = pd.concat(invalid_masks(old), axis=1).any(axis=1)
        new, q = old[~bad], old[bad]
        q.to_csv(out / f"{inc}_quarantine.csv", index=False)
        checks = {"no_invalid_in_staging": metrics(new)["invalid"] == 0, "every_row_accounted_for": len(new) + len(q) == len(old)}
    new.to_csv(out / f"{inc}_staging.csv", index=False)
    result = verify(inc, f"{inc}-A2", metrics(old), metrics(new), checks)
    if inc == "INC-06":
        result["after_metrics"]["quarantined"] = len(q)
    (out / f"{inc}_verification.json").write_text(json.dumps(result, indent=2))
    return result

def execute(approval_id):
    row = aw.latest(approval_id)
    inc = row["incident_id"]
    if row["status"] != "APPROVED" or row["action_id"] != f"{inc}-A2" or inc not in BATCH:
        raise PermissionError(f"Cannot execute: status is {row['status']} or action has no simulation")
    try:
        r = _recover(inc)
    except Exception as e:
        aw.record({**row, "status": "FAILED", "outcome": str(e)})
        raise
    aw.record({**row, "status": "EXECUTED", "before_metrics": r["before_metrics"],
               "after_metrics": r["after_metrics"], "outcome": r["recovery_status"]})
    return r
