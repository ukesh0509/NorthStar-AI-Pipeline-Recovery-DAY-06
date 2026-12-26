"""Create human-reviewable recovery proposals from deterministic incidents.

Member 2 only proposes and records a decision. Member 4 owns execution of a
local reversible simulation, and must verify the proposal is APPROVED first.
"""
from __future__ import annotations

import hashlib
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.ingestion import read_json as m1_read_json

REPO_ROOT = Path(__file__).resolve().parents[1]

PROPOSAL_TEMPLATES: dict[str, dict[str, Any]] = {
    "INC-01": {
        "action_type": "replay_batch_to_temporary_target",
        "purpose": "Replay only source orders not confirmed in the partial target into an isolated temporary target.",
        "preconditions": [
            "Confirm target order IDs against the partial-load fixture.",
            "Confirm candidate order IDs are absent from the target.",
            "Use the same run/batch identifier and enforce order_id idempotency.",
        ],
        "risk": "A replay without a key-based existence check could create duplicate orders.",
        "rollback_or_containment": "Discard the temporary target and preserve the original target and source batch.",
    },
    "INC-02": {
        "action_type": "deduplicate_staging_by_order_id",
        "purpose": "Build a deduplicated staging copy using order_id as the business key.",
        "preconditions": [
            "Confirm the batch ID and retry metadata.",
            "Confirm which row is canonical when duplicate rows differ.",
            "Write the result to a new staging location; never overwrite raw input.",
        ],
        "risk": "Incorrect canonical-row selection could discard a legitimate update.",
        "rollback_or_containment": "Keep the original retried batch unchanged and discard the staged output if validation fails.",
    },
    "INC-03": {
        "action_type": "reconcile_payment_references",
        "purpose": "Prepare a reconciliation worklist for missing, duplicate and amount-mismatched successful payments.",
        "preconditions": [
            "Confirm payment-provider references for all affected order IDs.",
            "Check duplicate payment IDs and settlement status with the source owner.",
            "Do not create, delete or alter financial transactions during reconciliation review.",
        ],
        "risk": "Incorrect financial adjustments can misstate collected revenue.",
        "rollback_or_containment": "Keep ledger inputs unchanged and leave disputed items in a reconciliation queue.",
    },
    "INC-04": {
        "action_type": "apply_approved_schema_mapping_in_staging",
        "purpose": "Test an explicitly approved compatibility mapping and type conversion on a staging copy.",
        "preconditions": [
            "Approve the mapping from order_timestamp to order_date with the source owner.",
            "Validate that order_timestamp values can be converted without loss.",
            "Validate the quantity string-to-integer conversion and reject malformed values.",
        ],
        "risk": "An incorrect rename or cast can silently corrupt dates or quantities.",
        "rollback_or_containment": "Discard the compatibility staging copy and retain the source schema and raw file.",
    },
    "INC-05": {
        "action_type": "backfill_late_records_to_staging",
        "purpose": "Backfill only records with event time before the successful watermark and arrival time after the cutoff.",
        "preconditions": [
            "Confirm the measured late-arriving order IDs and their arrival timestamps.",
            "Check that candidate order IDs are not already present in the target.",
            "Replay into an isolated staging target without advancing the watermark.",
        ],
        "risk": "An uncontrolled backfill may duplicate historical orders or alter aggregates.",
        "rollback_or_containment": "Remove only the temporary backfill output; keep the last successful watermark unchanged.",
    },
    "INC-06": {
        "action_type": "quarantine_invalid_rows",
        "purpose": "Separate invalid records from trusted staging data while preserving row-level defect reasons.",
        "preconditions": [
            "Confirm the measured invalid order IDs and defect categories.",
            "Confirm quarantine destination and retention rules.",
            "Verify valid rows remain unchanged and raw source data is read-only.",
        ],
        "risk": "Incorrect quarantine rules could exclude valid business records.",
        "rollback_or_containment": "Restore the prior staging snapshot and re-run validation; never rewrite raw inputs.",
    },
}


def _expected_outcome(report: dict[str, Any]) -> str:
    metrics = report["metrics"]
    incident_id = report["incident_id"]
    if incident_id == "INC-01":
        return (
            f"The temporary target should contain {metrics['source_rows']} distinct source orders, "
            f"including the {metrics['missing_order_count']} currently unconfirmed orders exactly once."
        )
    if incident_id == "INC-02":
        return (
            f"The staged output should contain {metrics['unique_order_ids']} unique order IDs "
            f"from {metrics['input_rows']} input rows, with no excess duplicate rows."
        )
    if incident_id == "INC-03":
        return (
            f"A reviewed worklist should identify {metrics['missing_successful_payment_refs']} missing successful references, "
            f"{metrics['duplicate_successful_payment_rows']} excess successful-payment rows, and "
            f"{metrics['mismatched_amount_refs']} amount mismatches. Financial source rows remain unchanged."
        )
    if incident_id == "INC-04":
        return "The staged dataset conforms to the stored schema contract or reports row-level conversion rejects."
    if incident_id == "INC-05":
        return (
            f"The temporary backfill should contain {metrics['late_arrival_records']} late-arriving records "
            "without reloading history or advancing the watermark."
        )
    if incident_id == "INC-06":
        return (
            f"The clean staging copy should contain {metrics['valid_rows']} valid rows and isolate "
            f"{metrics['invalid_rows_total']} invalid rows with defect reasons."
        )
    return "The approved local simulation should pass its documented post-action verification."


def _load_allowed_operations(config_path: Path | None = None) -> set[str]:
    cfg_file = Path(config_path) if config_path is not None else REPO_ROOT / "config/pipeline_config.json"
    cfg = m1_read_json(cfg_file)
    ops = cfg.get("allowed_recovery_operations")
    if not isinstance(ops, list) or not all(isinstance(op, str) and op.strip() for op in ops):
        raise ValueError(f"Invalid or missing allowed_recovery_operations in {cfg_file}")
    return {op.strip() for op in ops}


def build_proposals(
    reports: list[dict[str, Any]],
    *,
    config_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Build approval-gated proposals based on measured incident outputs."""
    allowed_operations = _load_allowed_operations(config_path)
    proposals: list[dict[str, Any]] = []
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    for report in reports:
        incident_id = report["incident_id"]
        template = PROPOSAL_TEMPLATES[incident_id]
        action_type = template["action_type"]
        allowlisted = action_type in allowed_operations
        allowlist_reason = (
            f"Operation {action_type!r} is authorized in config/pipeline_config.json allowed_recovery_operations."
            if allowlisted
            else f"Operation {action_type!r} is NOT authorized in config/pipeline_config.json allowed_recovery_operations; execution remains blocked even if reviewed."
        )
        batch_id = report["metrics"].get("batch_id") or report["run_id"]
        canonical_report = json.dumps(report, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        input_fingerprint = hashlib.sha256(canonical_report.encode("utf-8")).hexdigest()
        proposals.append({
            "proposal_id": f"PROP-{incident_id}",
            "incident_id": incident_id,
            "run_id": report["run_id"],
            "batch_id": batch_id,
            "action_type": action_type,
            "allowlisted": allowlisted,
            "allowlist_status": "ALLOWED" if allowlisted else "BLOCKED_NOT_ALLOWLISTED",
            "allowlist_reason": allowlist_reason,
            "purpose": template["purpose"],
            "preconditions": template["preconditions"],
            "expected_outcome": _expected_outcome(report),
            "risk": template["risk"],
            "rollback_or_containment": template["rollback_or_containment"],
            "requires_human_approval": True,
            "approval_status": "PENDING",
            "reviewed_by": None,
            "reviewer_role": None,
            "reviewed_at": None,
            "review_reason": None,
            "execution_status": "NOT_EXECUTED",
            "metrics_before": report["metrics"],
            "metrics_after": None,
            "evidence_refs": report["evidence_refs"],
            "input_fingerprint": input_fingerprint,
            "owner": "Member 4 – Recovery/UI Engineer",
            "created_by": "Member 2 – Reliability Engineer",
            "created_at": now,
        })
    return proposals


def _atomic_write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary_name, path)
    except Exception:
        try:
            os.unlink(temporary_name)
        except OSError:
            pass
        raise


def _recovery_action_contract(proposals: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Project full review proposals into the team's strict recovery-action contract."""
    status_map = {"PENDING": "PROPOSED", "APPROVED": "APPROVED", "REJECTED": "REJECTED"}
    return [
        {
            "action_id": proposal["proposal_id"],
            "incident_id": proposal["incident_id"],
            "purpose": proposal["purpose"],
            "preconditions": proposal["preconditions"],
            "expected_result": proposal["expected_outcome"],
            "risk": proposal["risk"],
            "rollback_or_containment": proposal["rollback_or_containment"],
            "requires_human_approval": True,
            "action_status": status_map[proposal["approval_status"]],
        }
        for proposal in proposals
    ]


def write_proposals(
    reports: list[dict[str, Any]],
    output_path: Path,
    actions_path: Path | None = None,
    *,
    config_path: Path | None = None,
) -> list[dict[str, Any]]:
    """Persist proposals while preserving prior approval/rejection decisions.

    Preserve decisions only for the same evidence fingerprint; changed evidence
    invalidates the review and requires a fresh human decision.
    """
    fresh = build_proposals(reports, config_path=config_path)
    existing: dict[str, dict[str, Any]] = {}
    if output_path.exists():
        try:
            previous = json.loads(output_path.read_text(encoding="utf-8"))
            if isinstance(previous, list):
                existing = {item.get("proposal_id"): item for item in previous if isinstance(item, dict)}
        except (OSError, json.JSONDecodeError):
            raise ValueError(f"Existing proposal file is unreadable; refusing to overwrite it: {output_path}")

    for proposal in fresh:
        old = existing.get(proposal["proposal_id"], {})
        old_decision = old.get("approval_status")
        same_inputs = bool(old.get("input_fingerprint")) and (
            old.get("input_fingerprint") == proposal.get("input_fingerprint")
        )
        if old_decision in {"APPROVED", "REJECTED"} and same_inputs:
            # Preserve a human decision only for the exact evidence snapshot that
            # was reviewed. Re-running detection on changed input invalidates it.
            for field in (
                "approval_status", "reviewed_by", "reviewer_role", "reviewed_at",
                "review_reason", "execution_status", "metrics_after",
            ):
                proposal[field] = old.get(field)
            proposal["created_at"] = old.get("created_at", proposal["created_at"])
        elif old_decision in {"APPROVED", "REJECTED"}:
            # Keep a trace in the proposal while the CSV audit remains the history.
            proposal["prior_review_invalidated"] = {
                "previous_status": old_decision,
                "previous_reviewer": old.get("reviewed_by"),
                "previous_reviewed_at": old.get("reviewed_at"),
                "reason": "The incident evidence changed; a fresh human decision is required.",
            }

    _atomic_write_json(output_path, fresh)
    if actions_path is not None:
        _atomic_write_json(actions_path, _recovery_action_contract(fresh))
    return fresh
