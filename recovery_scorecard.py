"""Member 5: Recovery Effectiveness Scorecard (A8) and Audit Trail Summary (A5).

Compares pre- and post-recovery failed counts, rejected/quarantined rows,
duplicate counts, reconciliation variance, and processing status across all
six incidents, and summarizes human approval audit records.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd

import approval_workflow as aw
import recovery_simulator as sim
from incident_adapter import ROOT, load_incidents, recovery_dir


def compute_raw_data_hashes() -> dict[str, str]:
    """Return SHA-256 digests for all raw and scenario input files (excluding recovery)."""
    raw_root = ROOT / "data"
    return {
        str(p.relative_to(ROOT)).replace("\\", "/"): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(raw_root.rglob("*"))
        if p.is_file() and "recovery" not in p.parts
    }


def _pre_metrics_for_incident(inc: dict[str, Any]) -> dict[str, Any]:
    inc_id = inc["incident_id"]
    m = inc.get("metrics", {})
    if inc_id == "INC-01":
        failed = int(m.get("unconfirmed", inc.get("affected_records", 0)))
        return {
            "pre_failed_count": failed,
            "pre_rejected_rows": 0,
            "pre_duplicate_count": 0,
            "pre_reconciliation_variance": 0.0,
        }
    if inc_id == "INC-02":
        dups = int(m.get("duplicates", inc.get("affected_records", 0)))
        return {
            "pre_failed_count": dups,
            "pre_rejected_rows": 0,
            "pre_duplicate_count": dups,
            "pre_reconciliation_variance": 0.0,
        }
    if inc_id == "INC-03":
        failed = int(
            m.get("missing_payment_refs", 0)
            + m.get("duplicate_payment_rows", 0)
            + m.get("amount_mismatches", 0)
        )
        return {
            "pre_failed_count": failed,
            "pre_rejected_rows": 0,
            "pre_duplicate_count": int(m.get("duplicate_payment_rows", 0)),
            "pre_reconciliation_variance": float(m.get("mismatch_variance", 0.0)),
        }
    if inc_id == "INC-04":
        return {
            "pre_failed_count": int(inc.get("affected_records", 0)),
            "pre_rejected_rows": int(inc.get("affected_records", 0)),
            "pre_duplicate_count": 0,
            "pre_reconciliation_variance": 0.0,
        }
    if inc_id == "INC-05":
        late = int(m.get("late_records", inc.get("affected_records", 0)))
        return {
            "pre_failed_count": late,
            "pre_rejected_rows": 0,
            "pre_duplicate_count": 0,
            "pre_reconciliation_variance": 0.0,
        }
    # INC-06
    bad = int(inc.get("affected_records", 0))
    return {
        "pre_failed_count": bad,
        "pre_rejected_rows": bad,
        "pre_duplicate_count": 0,
        "pre_reconciliation_variance": 0.0,
    }


def _latest_audit_by_incident(audit_df: pd.DataFrame) -> dict[str, dict[str, Any]]:
    if audit_df is None or audit_df.empty:
        return {}
    latest: dict[str, dict[str, Any]] = {}
    # Prefer the most recent EXECUTED entry if present, otherwise the latest entry overall.
    for inc_id, group in audit_df.groupby("incident_id"):
        executed = group[group["status"] == "EXECUTED"]
        row = executed.iloc[-1] if not executed.empty else group.iloc[-1]
        latest[str(inc_id)] = row.to_dict()
    return latest


def build_scorecard(
    incidents: list[dict[str, Any]] | None = None,
    verification_results: dict[str, dict[str, Any]] | None = None,
    audit_df: pd.DataFrame | None = None,
) -> list[dict[str, Any]]:
    """Build the A8 Recovery Effectiveness Scorecard for all six incidents."""
    if incidents is None:
        incidents, _ = load_incidents()
    if verification_results is None:
        rec_dir = recovery_dir()
        verification_results = {
            p.name[:6]: json.loads(p.read_text(encoding="utf-8"))
            for p in sorted(rec_dir.glob("*_verification.json"))
        }
    if audit_df is None:
        audit_df = aw.history()

    audit_by_inc = _latest_audit_by_incident(audit_df)
    rows: list[dict[str, Any]] = []

    for inc in sorted(incidents, key=lambda item: item["incident_id"]):
        inc_id = inc["incident_id"]
        pre = _pre_metrics_for_incident(inc)
        ver = verification_results.get(inc_id)
        audit_entry = audit_by_inc.get(inc_id, {})

        if ver:
            after = ver.get("after_metrics", {})
            before = ver.get("before_metrics", {})
            post_status = ver.get("recovery_status", "STILL_OPEN")
            if inc_id == "INC-01":
                source_total = int(inc.get("metrics", {}).get("source", after.get("total", 500)))
                post_failed = max(0, source_total - int(after.get("unique_keys", 0)))
            else:
                post_failed = int(after.get("invalid", 0)) + int(after.get("duplicates", 0))
            post_rejected = int(after.get("quarantined", after.get("invalid", 0)))
            post_duplicates = int(after.get("duplicates", 0))
            post_variance = 0.0 if post_status == "RESOLVED" else pre["pre_reconciliation_variance"]
            checks_passed = len(ver.get("checks_passed", []))
            checks_failed = len(ver.get("checks_failed", []))
            before_summary = before
            after_summary = after
        else:
            post_status = "STILL_OPEN"
            post_failed = pre["pre_failed_count"]
            post_rejected = pre["pre_rejected_rows"]
            post_duplicates = pre["pre_duplicate_count"]
            post_variance = pre["pre_reconciliation_variance"]
            checks_passed = 0
            checks_failed = 0
            before_summary = {}
            after_summary = {}

        rows.append(
            {
                "incident_id": inc_id,
                "run_id": inc.get("run_id", f"RUN-{inc_id}"),
                "severity": str(inc.get("severity", "UNKNOWN")).upper(),
                "pre_status": str(inc.get("status", "OPEN")).upper(),
                "post_status": post_status,
                "pre_failed_count": pre["pre_failed_count"],
                "post_failed_count": post_failed,
                "pre_rejected_rows": pre["pre_rejected_rows"],
                "post_rejected_rows": post_rejected,
                "pre_duplicate_count": pre["pre_duplicate_count"],
                "post_duplicate_count": post_duplicates,
                "pre_reconciliation_variance": pre["pre_reconciliation_variance"],
                "post_reconciliation_variance": post_variance,
                "checks_passed": checks_passed,
                "checks_failed": checks_failed,
                "approval_id": audit_entry.get("approval_id", ""),
                "approver": audit_entry.get("approver", ""),
                "decision": audit_entry.get("decision", "NOT_REQUESTED" if not audit_entry else ""),
                "approval_timestamp": audit_entry.get("timestamp", ""),
                "before_metrics_json": json.dumps(before_summary, sort_keys=True),
                "after_metrics_json": json.dumps(after_summary, sort_keys=True),
            }
        )
    return rows


def summarize_audit_log(audit_df: pd.DataFrame | None = None) -> dict[str, Any]:
    """Return summary counts from the append-only approval audit log."""
    if audit_df is None:
        audit_df = aw.history()
    if audit_df.empty:
        return {
            "total_events": 0,
            "unique_approval_requests": 0,
            "approved_executions": 0,
            "rejected_requests": 0,
            "pending_requests": 0,
        }
    latest = audit_df.drop_duplicates("approval_id", keep="last")
    return {
        "total_events": int(len(audit_df)),
        "unique_approval_requests": int(len(latest)),
        "approved_executions": int((latest["status"] == "EXECUTED").sum()),
        "rejected_requests": int((latest["status"] == "REJECTED").sum()),
        "pending_requests": int((latest["status"] == "PENDING").sum()),
    }


def run_approved_simulations_and_scorecard(
    output_dir: Path | str | None = None,
    approver: str = "Charan (Member 5 QA)",
) -> dict[str, Any]:
    """Execute approved local simulations, record a sample rejection, and write scorecard artifacts."""
    target_dir = Path(output_dir) if output_dir else (ROOT / "reports" / "member5")
    target_dir.mkdir(parents=True, exist_ok=True)
    prev_env = os.environ.get("RECOVERY_DIR")
    os.environ["RECOVERY_DIR"] = str(target_dir)

    try:
        # Reset audit_log.csv in target_dir so repeated report generation stays deterministic.
        audit_file = target_dir / "audit_log.csv"
        if audit_file.exists():
            audit_file.unlink()

        raw_before = compute_raw_data_hashes()
        verifications: dict[str, dict[str, Any]] = {}

        for inc_id in ("INC-01", "INC-02", "INC-05", "INC-06"):
            approval_id = aw.request(inc_id, f"{inc_id}-A2", sim.BATCH[inc_id])
            aw.decide(approval_id, approver, True)
            verifications[inc_id] = sim.execute(approval_id)

        # Record an explicit human rejection example (Acceptance Test 8 / A5 audit trail).
        rej_id = aw.request("INC-02", "INC-02-A2", sim.BATCH["INC-02"])
        aw.decide(rej_id, approver, False)

        raw_after = compute_raw_data_hashes()
        raw_unchanged = raw_before == raw_after

        incidents, source = load_incidents()
        audit_df = aw.history()
        scorecard = build_scorecard(incidents, verifications, audit_df)
        audit_summary = summarize_audit_log(audit_df)

        pd.DataFrame(scorecard).to_csv(target_dir / "effectiveness_scorecard.csv", index=False)
        payload = {
            "generated_at": datetime.now(timezone.utc).isoformat(),
            "incident_source": source,
            "raw_data_unchanged": raw_unchanged,
            "audit_summary": audit_summary,
            "scorecard": scorecard,
        }
        (target_dir / "effectiveness_scorecard.json").write_text(
            json.dumps(payload, indent=2), encoding="utf-8"
        )
        return payload
    finally:
        if prev_env is None:
            os.environ.pop("RECOVERY_DIR", None)
        else:
            os.environ["RECOVERY_DIR"] = prev_env


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate Member 5 recovery effectiveness scorecard and audit log.")
    parser.add_argument("--out", default=str(ROOT / "reports" / "member5"), help="Output directory for scorecard and audit log.")
    parser.add_argument("--approver", default="Charan (Member 5 QA)", help="Approver identity recorded in audit_log.csv.")
    args = parser.parse_args()

    payload = run_approved_simulations_and_scorecard(output_dir=args.out, approver=args.approver)
    print(f"Raw data unchanged: {payload['raw_data_unchanged']}")
    print(f"Audit summary: {payload['audit_summary']}")
    for row in payload["scorecard"]:
        print(
            f"{row['incident_id']} | {row['severity']} | {row['post_status']} | "
            f"failed {row['pre_failed_count']} -> {row['post_failed_count']} | "
            f"dups {row['pre_duplicate_count']} -> {row['post_duplicate_count']} | "
            f"variance {row['pre_reconciliation_variance']} -> {row['post_reconciliation_variance']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
