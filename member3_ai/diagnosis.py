"""Member 3: turn deterministic evidence into validated, advisory explanations."""
from copy import deepcopy
import json
import re

POLICY = {
    "INC-01": (
        "The failed load task and missing target keys suggest an interrupted or incomplete load; the logs do not establish the underlying infrastructure failure.",
        "replay_batch_to_temporary_target",
        ["Confirm missing order keys and the original batch ID.",
         "After human approval, replay only absent keys into a temporary target using order_id as the idempotent key.",
         "Rerun source-to-target count and uniqueness checks; discard the temporary target if validation fails."],
        ["Blind replay can create duplicate orders.", "The original target and raw source must remain unchanged."],
    ),
    "INC-02": (
        "The retry-after-timeout log and duplicated business keys suggest the same batch was loaded again without an effective idempotency guard.",
        "deduplicate_staging_by_order_id",
        ["Confirm the retry metadata and compare duplicate rows by order_id.",
         "After human approval, deduplicate a staging copy; stop on conflicting versions until their canonical record is confirmed.",
         "Repeat the replay test and verify unique keys and unchanged raw input."],
        ["Selecting the wrong canonical row can discard a legitimate update.", "Do not overwrite the retried source batch."],
    ),
    "INC-03": (
        "Missing successful references, repeated successful payments and amount differences suggest a reconciliation integrity problem. Provider-side causes require confirmation.",
        "reconcile_payment_references",
        ["Prepare a worklist of missing, duplicate and amount-mismatched references from the deterministic report.",
         "Request human review and confirm settlement status with the payment-source owner.",
         "Recalculate reconciliation after verified corrections; never fabricate, delete or alter financial transactions."],
        ["Unverified adjustments could misstate revenue.", "The net variance includes duplicate successful payments; preserve the source ledger."],
    ),
    "INC-04": (
        "The schema validation failure suggests an incompatible source change; the new timestamp field may replace the old date field, but semantic equivalence is not proven.",
        "apply_approved_schema_mapping_in_staging",
        ["Hold the incompatible batch and request confirmation of the field mapping and quantity type from the source owner.",
         "Keep the schema conversion blocked until the operation is explicitly allowlisted and human-approved.",
         "If authorization is later granted, test conversion on a staging copy and rerun schema checks before considering publication."],
        ["A guessed mapping or cast can corrupt dates and quantities.", "Schema recovery is not authorized by the current shared configuration."],
    ),
    "INC-05": (
        "Events preceding the successful watermark that arrived after the cutoff suggest delayed upstream delivery and a risk of exclusion from incremental processing.",
        "backfill_late_records_to_staging",
        ["Verify the event dates, arrival timestamps, watermark and candidate order IDs.",
         "After human approval, backfill only missing candidate keys into isolated staging without advancing the watermark.",
         "Verify the late-record results and duplicate checks; retain the original watermark."],
        ["An unscoped backfill could duplicate historical records or change aggregates.", "The detector does not prove that every late record is absent from the target."],
    ),
    "INC-06": (
        "The failed date, key-presence and quantity checks suggest insufficient upstream validation or malformed source records; the source system cause requires investigation.",
        "quarantine_invalid_rows",
        ["Confirm the affected IDs and recorded defect reasons.",
         "After human approval, quarantine invalid rows in separate staging while preserving valid rows and raw input.",
         "Rerun quality checks and withhold publication until quality and completeness are reviewed."],
        ["Overbroad isolation could exclude valid records.", "Key presence is tested; no master data is supplied to prove foreign-key existence."],
    ),
}
IDS = set(POLICY)
LABEL = "Rule-based fallback hypothesis; verify against deterministic evidence."
AI_LABEL = "AI-generated hypothesis; verify against deterministic evidence."

def validate_schema(value, schema, path="$"):
    """Validate the subset used by the team's existing incident JSON contract."""
    kind = schema.get("type")
    if kind == "object":
        if not isinstance(value, dict):
            raise ValueError(f"{path}: expected object")
        if set(schema.get("required", [])) - value.keys():
            raise ValueError(f"{path}: missing required keys")
        props = schema.get("properties", {})
        if schema.get("additionalProperties") is False and value.keys() - props.keys():
            raise ValueError(f"{path}: unexpected keys")
        for key, definition in props.items():
            if key in value:
                validate_schema(value[key], definition, f"{path}.{key}")
    elif kind == "array":
        if not isinstance(value, list):
            raise ValueError(f"{path}: expected array")
        for i, item in enumerate(value):
            validate_schema(item, schema.get("items", {}), f"{path}[{i}]")
    elif kind == "string":
        if not isinstance(value, str):
            raise ValueError(f"{path}: expected string")
        if "pattern" in schema and not re.fullmatch(schema["pattern"], value):
            raise ValueError(f"{path}: pattern mismatch")
    elif kind:
        raise ValueError(f"{path}: unsupported schema type {kind}")
    if "enum" in schema and value not in schema["enum"]:
        raise ValueError(f"{path}: value outside enum")

def validate_report(report, source, schema):
    validate_schema(report, schema)
    for key in ("incident_id", "summary", "evidence_refs"):
        if report[key] != source[key]:
            raise ValueError(f"Deterministic field changed: {key}")
    if not report["recommended_actions"] or not report["risks"]:
        raise ValueError("A report needs actions and risks.")
    return True

def validated_hypothesis(value):
    if not isinstance(value, dict) or set(value) != {"likely_cause", "confidence"}:
        raise ValueError("Unexpected model response fields")
    cause = value["likely_cause"]
    if (not isinstance(cause, str) or not cause.strip() or len(cause) > 450
            or any(c.isnumeric() for c in cause) or "\n" in cause or "\r" in cause
            or re.search(r"\b(execute|delete|drop|truncate|sudo|powershell|curl|insert|update|alter)\b", cause, re.I)
            or value["confidence"] not in ("LOW", "MEDIUM", "HIGH")):
        raise ValueError("Model hypothesis failed the safety/format guard")
    # A hypothesis is not verified fact; cap model confidence to MEDIUM.
    return cause.strip(), "LOW" if value["confidence"] == "LOW" else "MEDIUM"

def diagnose(source, schema, config, provider=None):
    """Return (schema-conforming report, mode record). Never execute recommendations."""
    for key in ("incident_id", "run_id", "rule_id", "severity", "status", "summary", "metrics", "evidence_refs"):
        if key not in source:
            raise ValueError(f"Missing deterministic input: {key}")
    iid = source["incident_id"]
    if iid not in IDS or not isinstance(source["metrics"], dict):
        raise ValueError("Unknown incident or invalid metrics")
    if (not isinstance(source["summary"], str) or not isinstance(source["evidence_refs"], list)
            or not source["evidence_refs"] or not all(isinstance(x, str) and x for x in source["evidence_refs"])):
        raise ValueError("Missing summary or evidence")
    fallback, operation, steps, risks = POLICY[iid]
    allowed = operation in config["allowed_recovery_operations"]
    actions = list(steps)
    if not allowed:
        actions.insert(0, "BLOCKED: operation is outside the configured allowlist; no state-changing recovery is authorized.")
    report = {"incident_id": iid, "summary": source["summary"],
              "evidence_refs": deepcopy(source["evidence_refs"]),
              "likely_cause": fallback, "recommended_actions": actions,
              "risks": list(risks), "confidence": "MEDIUM", "hypothesis_label": LABEL}
    mode = {"incident_id": iid, "mode": "FALLBACK", "reason": "No external model requested",
            "operation": operation, "allowlisted": allowed, "requires_human_approval": True,
            "execution_status": "NOT_EXECUTED"}
    if provider is not None:
        # Only selected report context is sent, never source records or credentials.
        evidence = {"incident_id": iid, "summary": source["summary"],
                    "metrics": deepcopy(source["metrics"]),
                    "evidence_refs": deepcopy(source["evidence_refs"]),
                    "logs": deepcopy(source.get("run_context", {}).get("logs", []))}
        try:
            answer = provider(evidence)
            report["likely_cause"], report["confidence"] = validated_hypothesis(answer)
            report["hypothesis_label"] = AI_LABEL
            mode.update(mode="AI", reason="Validated model hypothesis; actions remain deterministic")
        except Exception as exc:
            # Do not log HTTP response/authentication data or secrets.
            mode["reason"] = f"AI unavailable or invalid output ({type(exc).__name__}); fallback used"
    validate_report(report, source, schema)
    return report, mode

def require_all_incidents(rows):
    if not isinstance(rows, list) or len(rows) != len(IDS) or any(not isinstance(x, dict) for x in rows):
        raise ValueError("Expected all six incident reports")
    if {r.get("incident_id") for r in rows} != IDS:
        raise ValueError("Missing, duplicate or unexpected incident IDs")
    return rows
