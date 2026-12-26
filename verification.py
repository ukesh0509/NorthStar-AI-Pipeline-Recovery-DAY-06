"""Deterministic before/after checks."""
from datetime import datetime, timezone
import pandas as pd
from incident_adapter import invalid_masks

def metrics(df):
    bad = pd.concat(invalid_masks(df), axis=1).any(axis=1)
    return {"total": len(df), "valid": int((~bad).sum()), "invalid": int(bad.sum()),
            "duplicates": int(df.order_id.duplicated().sum()), "unique_keys": int(df.order_id.nunique())}

def verify(incident_id, action_id, before, after, checks):
    passed = [k for k, ok in checks.items() if ok]
    failed = [k for k, ok in checks.items() if not ok]
    status = "RESOLVED" if passed and not failed else "PARTIALLY_RESOLVED" if passed else "STILL_OPEN"
    return {"incident_id": incident_id, "action_id": action_id, "before_metrics": before, "after_metrics": after,
            "checks_passed": passed, "checks_failed": failed, "recovery_status": status,
            "verification_timestamp": datetime.now(timezone.utc).isoformat()}
