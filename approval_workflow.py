"""Human approval gate with a persistent, append-only CSV audit log."""
import json, uuid
from datetime import datetime, timezone
import pandas as pd
from incident_adapter import recovery_dir, csv

COLS = ["approval_id", "incident_id", "action_id", "approver", "decision", "status", "timestamp",
        "input_batch", "before_metrics", "after_metrics", "outcome"]

def history():
    f = recovery_dir() / "audit_log.csv"
    return csv(f) if f.exists() else pd.DataFrame(columns=COLS)

def record(row):
    row = {**row, "timestamp": datetime.now(timezone.utc).isoformat()}
    for k in ("before_metrics", "after_metrics"):
        if isinstance(row.get(k), dict):
            row[k] = json.dumps(row[k])
    f = recovery_dir() / "audit_log.csv"
    pd.DataFrame([row], columns=COLS).to_csv(f, mode="a", header=not f.exists(), index=False)

def latest(approval_id):
    h = history()
    rows = h[h.approval_id == approval_id]
    if rows.empty:
        raise PermissionError("Unknown approval ID")
    return rows.iloc[-1].to_dict()

def request(incident_id, action_id, input_batch):
    aid = "APR-" + uuid.uuid4().hex[:8]
    record({"approval_id": aid, "incident_id": incident_id, "action_id": action_id,
            "input_batch": input_batch, "decision": "PENDING", "status": "PENDING"})
    return aid

def decide(approval_id, approver, approve):
    row = latest(approval_id)
    if row["status"] != "PENDING":
        raise ValueError("Request already decided")
    if not approver.strip():
        raise ValueError("Approver name or role is required")
    d = "APPROVED" if approve else "REJECTED"
    record({**row, "approver": approver.strip(), "decision": d, "status": d})
