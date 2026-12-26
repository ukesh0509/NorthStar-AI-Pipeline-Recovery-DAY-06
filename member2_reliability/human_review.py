"""Human approval/rejection recording and approval-gate checks.

Recording approval is NOT recovery execution. Member 4's simulator must call
require_approved_proposal() immediately before any state-changing simulation.
"""
from __future__ import annotations

import csv
import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.ingestion import read_json as m1_read_json

REPO_ROOT = Path(__file__).resolve().parents[1]


class ReviewError(RuntimeError):
    """Raised when a review request is invalid or unsafe."""


AUDIT_COLUMNS = [
    "proposal_id", "incident_id", "run_id", "batch_id", "action_type",
    "allowlisted", "input_fingerprint", "decision", "approver", "approver_role",
    "reviewed_at", "reason", "metrics_before_json", "metrics_after_json",
    "execution_status",
]


def _load_allowed_operations(config_path: Path | None = None) -> set[str]:
    cfg_file = Path(config_path) if config_path is not None else REPO_ROOT / "config/pipeline_config.json"
    if not cfg_file.is_file():
        raise ReviewError(f"Recovery blocked: pipeline config not found at {cfg_file}.")
    try:
        cfg = m1_read_json(cfg_file)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        raise ReviewError(f"Recovery blocked: could not read pipeline config: {exc}") from exc
    ops = cfg.get("allowed_recovery_operations")
    if not isinstance(ops, list) or not all(isinstance(op, str) and op.strip() for op in ops):
        raise ReviewError("Recovery blocked: allowed_recovery_operations missing or invalid in pipeline config.")
    return {op.strip() for op in ops}


def _atomic_write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def load_proposal(proposals_path: Path, incident_id: str) -> dict[str, Any]:
    if not proposals_path.exists():
        raise ReviewError(f"Proposal file not found: {proposals_path}. Run detection first.")
    try:
        proposals = json.loads(proposals_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReviewError(f"Could not read proposal file: {exc}") from exc
    if not isinstance(proposals, list):
        raise ReviewError("Proposal file must contain a JSON array.")
    proposal = next((p for p in proposals if isinstance(p, dict) and p.get("incident_id") == incident_id), None)
    if proposal is None:
        raise ReviewError(f"No proposal found for {incident_id}. Run detection for all incidents first.")
    return proposal


def require_approved_proposal(
    proposals_path: Path,
    incident_id: str,
    *,
    config_path: Path | None = None,
    expected_fingerprint: str | None = None,
) -> dict[str, Any]:
    """Return the proposal only when it has a valid, allowlisted human approval.

    Member 4 must invoke this guard before executing a recovery simulation.
    This function is read-only and never performs an action.
    """
    proposal = load_proposal(proposals_path, incident_id)
    if proposal.get("requires_human_approval") is not True:
        raise ReviewError("Proposal is not explicitly configured to require human approval.")
    if proposal.get("approval_status") != "APPROVED":
        raise ReviewError(
            f"Recovery blocked: {incident_id} approval status is "
            f"{proposal.get('approval_status', 'MISSING')}. A human must approve it first."
        )
    if (
        not proposal.get("reviewed_by")
        or not proposal.get("reviewer_role")
        or not proposal.get("reviewed_at")
        or not proposal.get("review_reason")
    ):
        raise ReviewError(
            "Recovery blocked: approval record is incomplete (approver, role, timestamp, and reason required)."
        )
    fingerprint = proposal.get("input_fingerprint")
    if not isinstance(fingerprint, str) or len(fingerprint) != 64:
        raise ReviewError("Recovery blocked: proposal is missing a valid SHA-256 evidence fingerprint.")
    if expected_fingerprint is not None and fingerprint != expected_fingerprint:
        raise ReviewError(
            f"Recovery blocked: evidence fingerprint changed for {incident_id}; a fresh human decision is required."
        )
    allowed_operations = _load_allowed_operations(config_path)
    action_type = proposal.get("action_type")
    if action_type not in allowed_operations:
        raise ReviewError(
            f"Recovery blocked: operation {action_type!r} for {incident_id} is not authorized by "
            "allowed_recovery_operations in config/pipeline_config.json."
        )
    if proposal.get("execution_status") not in {"NOT_EXECUTED", "READY_FOR_MEMBER4"}:
        raise ReviewError(f"Recovery blocked: unexpected execution status {proposal.get('execution_status')!r}.")
    return proposal


def _sync_action_contract(proposals_path: Path, proposals: list[dict[str, Any]]) -> None:
    """Keep the compact team contract synchronized with the human decision."""
    actions_path = proposals_path.with_name("recovery_actions.json")
    if not actions_path.exists():
        return
    try:
        actions = json.loads(actions_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ReviewError(f"Could not read recovery action contract: {exc}") from exc
    status_map = {"PENDING": "PROPOSED", "APPROVED": "APPROVED", "REJECTED": "REJECTED"}
    by_id = {item["proposal_id"]: item for item in proposals}
    for action in actions:
        proposal = by_id.get(action.get("action_id"))
        if proposal:
            action["action_status"] = status_map[proposal["approval_status"]]
    _atomic_write_json(actions_path, actions)


def record_human_decision(
    proposals_path: Path,
    audit_path: Path,
    *,
    incident_id: str,
    decision: str,
    approver: str,
    reason: str,
    approver_role: str = "Human Reviewer",
) -> dict[str, Any]:
    """Record one explicit decision. This function never runs a recovery action."""
    decision_normalized = decision.strip().upper()
    approver = approver.strip()
    reason = reason.strip()
    approver_role = approver_role.strip()

    if decision_normalized not in {"APPROVE", "REJECT"}:
        raise ReviewError("Decision must be APPROVE or REJECT.")
    if not approver:
        raise ReviewError("Approver identity is required.")
    if not approver_role:
        raise ReviewError("Approver role is required.")
    if not reason:
        raise ReviewError("A review reason is required for the audit trail.")

    proposals = json.loads(proposals_path.read_text(encoding="utf-8")) if proposals_path.exists() else None
    if not isinstance(proposals, list):
        raise ReviewError("Proposal file is missing or must contain a JSON array. Run detection first.")
    proposal = next((p for p in proposals if isinstance(p, dict) and p.get("incident_id") == incident_id), None)
    if proposal is None:
        raise ReviewError(f"No proposal found for {incident_id}. Run detection for all incidents first.")
    if proposal.get("requires_human_approval") is not True:
        raise ReviewError("This proposal is not configured for human approval.")
    if proposal.get("approval_status") != "PENDING":
        raise ReviewError(f"Proposal is already reviewed: {proposal.get('approval_status')}.")

    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    status = "APPROVED" if decision_normalized == "APPROVE" else "REJECTED"
    proposal["approval_status"] = status
    proposal["reviewed_by"] = approver
    proposal["reviewer_role"] = approver_role
    proposal["reviewed_at"] = now
    proposal["review_reason"] = reason
    # Approval is authorization for Member 4 to consider a simulation, not execution.
    proposal["execution_status"] = "NOT_EXECUTED"

    audit_path.parent.mkdir(parents=True, exist_ok=True)
    write_header = not audit_path.exists() or audit_path.stat().st_size == 0
    with audit_path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=AUDIT_COLUMNS)
        if write_header:
            writer.writeheader()
        writer.writerow({
            "proposal_id": proposal["proposal_id"],
            "incident_id": proposal["incident_id"],
            "run_id": proposal["run_id"],
            "batch_id": proposal.get("batch_id", proposal["run_id"]),
            "action_type": proposal["action_type"],
            "allowlisted": proposal.get("allowlisted", False),
            "input_fingerprint": proposal.get("input_fingerprint", ""),
            "decision": status,
            "approver": approver,
            "approver_role": approver_role,
            "reviewed_at": now,
            "reason": reason,
            "metrics_before_json": json.dumps(proposal.get("metrics_before", {}), sort_keys=True),
            "metrics_after_json": "",
            "execution_status": "NOT_EXECUTED",
        })
        handle.flush()
        os.fsync(handle.fileno())

    _atomic_write_json(proposals_path, proposals)
    _sync_action_contract(proposals_path, proposals)
    return {
        "proposal_id": proposal["proposal_id"],
        "incident_id": incident_id,
        "approval_status": status,
        "reviewed_by": approver,
        "reviewer_role": approver_role,
        "reviewed_at": now,
        "execution_status": "NOT_EXECUTED",
        "message": "Human decision recorded. No recovery action was executed and raw data was not changed.",
    }
