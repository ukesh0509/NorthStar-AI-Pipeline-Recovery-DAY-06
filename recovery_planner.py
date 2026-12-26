"""Deterministic recovery actions that follow contracts/recovery_action.schema.json."""
# (purpose, precondition, expected result, risk, rollback, needs approval)
INSPECT = "Read-only, no rollback needed"
STAGE = "Delete the staging output; raw data is untouched"
PLANS = {
 "01": [("Compare source and loaded order_id keys", "Source and partial target readable", "Unconfirmed rows identified", "LOW", INSPECT, False),
        ("Replay only unconfirmed rows to a temporary target", "Key comparison reviewed", "One row per source order_id", "MEDIUM: duplicate load", STAGE, True)],
 "02": [("Find repeated order_id values and compare row values", "Retried batch readable", "Duplicates and conflicts listed", "LOW", INSPECT, False),
        ("Deduplicate staging by order_id (idempotent rerun)", "No conflicting duplicate rows", "One row per order_id", "MEDIUM: wrong row kept", STAGE, True)],
 "03": [("List missing, duplicate and mismatched payment references", "Orders and payments readable", "Exception list", "LOW", INSPECT, False),
        ("Escalate exceptions to finance; never edit amounts or invent payments", "Exception list reviewed", "Each exception has an owner", "HIGH: financial accuracy", "Keep affected orders on hold", True)],
 "04": [("Compare source columns and types with the contract", "Schema contract available", "Drift list", "LOW", INSPECT, False),
        ("Map order_timestamp to order_date and cast quantity in staging", "Mapping owner agrees", "Rows pass contract validation", "MEDIUM: bad conversion", STAGE, True)],
 "05": [("Select records earlier than the watermark", "Watermark available", "Late records listed", "LOW", INSPECT, False),
        ("Backfill only late records into staging", "No conflicting order_id", "Late rows staged once; history not reloaded", "MEDIUM: double counting", STAGE, True)],
 "06": [("Run quality rules on the batch", "Quality batch readable", "Invalid rows identified", "LOW", INSPECT, False),
        ("Quarantine invalid rows and stage valid rows", "Rule results reviewed", "Staging has no invalid rows", "MEDIUM: valid data excluded", STAGE, True)],
}
SIMULATED = {f"INC-{n}-A2" for n in ("01", "02", "05", "06")}

def plan(incident_id):
    return [{"action_id": f"{incident_id}-A{i}", "incident_id": incident_id, "purpose": p, "preconditions": [c],
             "expected_result": e, "risk": r, "rollback_or_containment": b, "requires_human_approval": h,
             "action_status": "PROPOSED"} for i, (p, c, e, r, b, h) in enumerate(PLANS[incident_id[-2:]], 1)]
