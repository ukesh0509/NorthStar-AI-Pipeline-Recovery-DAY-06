"""Loads Member 2/3 output if present; otherwise a labelled STAND-IN computes metrics from the fixtures."""
import json, os
from pathlib import Path
import pandas as pd

ROOT = Path(__file__).parent
SC = ROOT / "data" / "scenarios"

def recovery_dir():
    d = Path(os.getenv("RECOVERY_DIR", ROOT / "data" / "recovery"))
    d.mkdir(parents=True, exist_ok=True)
    return d

def csv(path):
    return pd.read_csv(path, dtype=str, keep_default_na=False)

def read(folder, name):
    return csv(SC / folder / name)

def invalid_masks(df):
    return {
        "invalid_order_dates": pd.to_datetime(df.order_date, format="%Y-%m-%d", errors="coerce").isna(),
        "missing_customer_keys": df.customer_id.str.strip() == "",
        "missing_product_keys": df.product_id.str.strip() == "",
        "negative_quantities": pd.to_numeric(df.quantity, errors="coerce").fillna(-1) < 0,
    }

def payment_metrics():
    o = read("INC-03_Payment_Mismatch", "orders_batch.csv")
    p = read("INC-03_Payment_Mismatch", "payments_batch.csv")
    s = p[p.payment_status == "SUCCESS"]
    first = s.drop_duplicates("order_id").merge(o, on="order_id")
    due = first.quantity.astype(float) * first.unit_price.astype(float) - first.discount.astype(float)
    diff = (first.amount.astype(float) - due).round(2)
    return {"missing_payment_refs": int((~o.order_id.isin(s.order_id)).sum()),
            "duplicate_payment_rows": int(s.order_id.duplicated().sum()),
            "amount_mismatches": int((diff.abs() > 0.01).sum()),
            "mismatch_variance": round(float(diff[diff.abs() > 0.01].sum()), 2)}

def _computed():
    src = read("INC-01_Partial_Load", "source_orders.csv")
    part = read("INC-01_Partial_Load", "loaded_partial.csv")
    dup = read("INC-02_Duplicate_Batch", "retried_batch.csv")
    actual = json.loads((SC / "INC-04_Schema_Drift" / "source_schema.json").read_text())["columns"]
    exp = json.loads((ROOT / "config" / "schema_contract.json").read_text())["tables"]["orders_batch.csv"]["columns"]
    late = read("INC-05_Late_Arrivals", "late_arrivals.csv")
    wm = json.loads((SC / "INC-05_Late_Arrivals" / "watermark.json").read_text())["last_successful_watermark"]
    q = read("INC-06_Quality_Breach", "orders_with_quality_breach.csv")
    masks = invalid_masks(q)
    pay = payment_metrics()
    n_dup = int(dup.order_id.duplicated().sum())
    n_miss = int((~src.order_id.isin(part.order_id)).sum())
    n_late = int((pd.to_datetime(late.order_date, utc=True) < pd.to_datetime(wm)).sum())
    n_bad = int(pd.concat(masks, axis=1).any(axis=1).sum())
    drift = {"removed": sorted(set(exp) - set(actual)), "added": sorted(set(actual) - set(exp)),
             "type_changed": {c: [exp[c], actual[c]] for c in set(exp) & set(actual) if exp[c] != actual[c]}}
    # (id, title, severity, status, stage, records, metrics, impact, cause hypothesis)
    rows = [
     ("01", "Partial pipeline load", "CRITICAL", "OPEN", "load", n_miss, {"source": len(src), "loaded": len(part), "unconfirmed": n_miss}, f"{n_miss} orders missing from revenue", "Load stopped before completion"),
     ("02", "Duplicate batch after retry", "CRITICAL", "OPEN", "retry", n_dup, {"rows": len(dup), "duplicates": n_dup}, f"{n_dup} duplicate orders inflate counts", "Retry was not idempotent"),
     ("03", "Payment reconciliation mismatch", "CRITICAL", "OPEN", "reconcile", pay["missing_payment_refs"] + pay["duplicate_payment_rows"] + pay["amount_mismatches"], pay, f"{pay['missing_payment_refs']} orders lack successful payment; mismatch variance {pay['mismatch_variance']}", "Pending, repeated or incorrect payment rows"),
     ("04", "Schema drift", "HIGH", "OPEN", "schema_validate", len(read("INC-04_Schema_Drift", "source_schema_drift.csv")), drift, "Order ingestion blocked", "Source system changed its schema"),
     ("05", "Late-arriving data", "MEDIUM", "OPEN", "watermark_check", n_late, {"late_records": n_late}, f"{n_late} records may be missed", "Events arrived after the watermark advanced"),
     ("06", "Data-quality threshold breach", "HIGH", "OPEN", "quality_check", n_bad, {k: int(v.sum()) for k, v in masks.items()}, f"{n_bad} invalid rows put dashboard accuracy at risk", "Upstream validation gap")]
    return [dict(zip(("incident_id", "title", "severity", "status", "affected_stage", "affected_records", "metrics", "business_impact", "likely_cause"), ("INC-" + r[0], *r[1:])),
                 run_id="RUN-INC-" + r[0], rule_id="STANDIN-" + r[0], evidence_refs=[f"pipeline_logs.csv:RUN-INC-{r[0]}"]) for r in rows]

def load_incidents():
    real = ROOT / "reports" / "incidents.json"
    if real.exists():
        base = {i["incident_id"]: i for i in _computed()}
        merged = [{**base[i["incident_id"]], **i} for i in json.loads(real.read_text())]
        return merged, "Member 2 output (reports/incidents.json); display-only fields it omits come from the stand-in"
    return _computed(), "STAND-IN adapter (Member 2 output not found; severity is provisional)"
