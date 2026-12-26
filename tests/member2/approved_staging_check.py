#!/usr/bin/env python3
"""Disposable local SQLite staging verification for Member 2 + Member 1.

Usage:
    python tests/member2/approved_staging_check.py --approve-temporary-tests "Siddiq - temporary tests only"

Safety guarantees:
- Requires explicit --approve-temporary-tests approval text.
- Runs strictly inside a disposable TemporaryDirectory deleted before exit.
- Never modifies data/raw/, data/scenarios/, or live reports/member2/recovery_proposals.json.
- Never advances the INC-05 watermark or publishes staged records.
- Verifies INC-04 remains blocked by config/pipeline_config.json allowlist even after temporary review.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from member2_reliability.detector import analyze_all
from member2_reliability.human_review import (
    ReviewError,
    record_human_decision,
    require_approved_proposal,
)
from member2_reliability.proposals import write_proposals
from run_member1 import late_candidates
from src.ingestion import read_csv, read_json, verify_shared_checksums
from src.staging import BatchStore


def _sha256_or_none(path: Path) -> str | None:
    if not path.is_file():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_temporary_checks(root: Path, approver: str) -> dict[str, Any]:
    approver = approver.strip()
    if not approver:
        raise PermissionError("Explicit temporary-test approval identity is required.")

    checksums_before = verify_shared_checksums(root)
    live_proposals_path = root / "reports/member2/recovery_proposals.json"
    live_actions_path = root / "reports/member2/recovery_actions.json"
    live_audit_path = root / "reports/member2/human_approval_audit.csv"
    live_proposals_before = _sha256_or_none(live_proposals_path)
    live_actions_before = _sha256_or_none(live_actions_path)
    live_audit_before = _sha256_or_none(live_audit_path)
    config_path = root / "config/pipeline_config.json"

    sandbox_path_str = ""
    with tempfile.TemporaryDirectory(prefix="member2_temp_staging_") as tmp:
        sandbox = Path(tmp).resolve()
        sandbox_path_str = str(sandbox)
        tmp_proposals = sandbox / "recovery_proposals.json"
        tmp_actions = sandbox / "recovery_actions.json"
        tmp_audit = sandbox / "human_approval_audit.csv"

        reports = analyze_all(root)
        write_proposals(reports, tmp_proposals, tmp_actions, config_path=config_path)

        # Confirm every fresh proposal starts PENDING before temporary test approvals.
        initial_proposals = json.loads(tmp_proposals.read_text(encoding="utf-8"))
        assert len(initial_proposals) == 6
        assert all(p["approval_status"] == "PENDING" for p in initial_proposals)

        # 1) INC-01: partial load replay + controlled rollback + idempotent replay
        record_human_decision(
            tmp_proposals,
            tmp_audit,
            incident_id="INC-01",
            decision="APPROVE",
            approver=approver,
            approver_role="Temporary Staging Verifier",
            reason="Authorized disposable local SQLite partial-load replay and rollback test only.",
        )
        inc01_fp = next(p["input_fingerprint"] for p in initial_proposals if p["incident_id"] == "INC-01")
        inc01_gate = require_approved_proposal(
            tmp_proposals, "INC-01", config_path=config_path, expected_fingerprint=inc01_fp
        )
        inc01_dir = root / "data/scenarios/INC-01_Partial_Load"
        _, source = read_csv(inc01_dir / "source_orders.csv")
        _, partial = read_csv(inc01_dir / "loaded_partial.csv")
        _, missing = read_csv(inc01_dir / "not_yet_loaded.csv")

        partial_store = BatchStore(sandbox / "inc01_partial.sqlite", sandbox=sandbox, approved_by=approver)
        seeded = partial_store.load("inc01-initial-partial", partial)
        rollback_triggered = False
        try:
            partial_store.load("inc01-missing-replay", missing, fail_after=5)
        except RuntimeError:
            rollback_triggered = True
        assert rollback_triggered, "Controlled failure did not trigger rollback."
        after_rollback = partial_store.count()
        assert after_rollback == 320, f"Expected 320 after rollback, got {after_rollback}"
        recovered = partial_store.load("inc01-missing-replay", missing)
        replayed = partial_store.load("inc01-missing-replay", missing)
        assert recovered["after_rows"] == 500 and replayed["inserted_rows"] == 0

        # 2) INC-02: duplicate batch deduplication + idempotent retry
        record_human_decision(
            tmp_proposals,
            tmp_audit,
            incident_id="INC-02",
            decision="APPROVE",
            approver=approver,
            approver_role="Temporary Staging Verifier",
            reason="Authorized disposable local SQLite deduplication test only.",
        )
        inc02_fp = next(p["input_fingerprint"] for p in initial_proposals if p["incident_id"] == "INC-02")
        inc02_gate = require_approved_proposal(
            tmp_proposals, "INC-02", config_path=config_path, expected_fingerprint=inc02_fp
        )
        inc02_dir = root / "data/scenarios/INC-02_Duplicate_Batch"
        _, retried = read_csv(inc02_dir / "retried_batch.csv")
        batch_id = read_json(inc02_dir / "batch_metadata.json")["batch_id"]

        dup_store = BatchStore(sandbox / "inc02_retry.sqlite", sandbox=sandbox, approved_by=approver)
        dup_first = dup_store.load(batch_id, retried)
        dup_second = dup_store.load(batch_id, retried)
        assert dup_first["duplicate_input_rows"] == 500
        assert dup_first["after_rows"] == 500
        assert dup_second["inserted_rows"] == 0

        # 3) INC-05: late-arrival backfill in isolated staging, no publish / watermark advance
        record_human_decision(
            tmp_proposals,
            tmp_audit,
            incident_id="INC-05",
            decision="APPROVE",
            approver=approver,
            approver_role="Temporary Staging Verifier",
            reason="Authorized disposable local SQLite late-arrival backfill test only.",
        )
        inc05_fp = next(p["input_fingerprint"] for p in initial_proposals if p["incident_id"] == "INC-05")
        inc05_gate = require_approved_proposal(
            tmp_proposals, "INC-05", config_path=config_path, expected_fingerprint=inc05_fp
        )
        late_rows, watermark = late_candidates(root)
        late_store = BatchStore(sandbox / "inc05_late.sqlite", sandbox=sandbox, approved_by=approver)
        late_first = late_store.load("inc05-late-backfill", late_rows)
        late_second = late_store.load("inc05-late-backfill", late_rows)
        assert late_first["inserted_rows"] == 20 and late_second["inserted_rows"] == 0

        # 4) INC-04: remains blocked by config allowlist even if approved in temp review
        record_human_decision(
            tmp_proposals,
            tmp_audit,
            incident_id="INC-04",
            decision="APPROVE",
            approver=approver,
            approver_role="Temporary Staging Verifier",
            reason="Verify config allowlist blocks unauthorized schema mapping execution.",
        )
        inc04_blocked = False
        inc04_block_reason = ""
        try:
            require_approved_proposal(tmp_proposals, "INC-04", config_path=config_path)
        except ReviewError as exc:
            inc04_blocked = True
            inc04_block_reason = str(exc)
        assert inc04_blocked, "INC-04 must remain blocked when not in allowed_recovery_operations."

    sandbox_deleted = not Path(sandbox_path_str).exists()
    assert sandbox_deleted, "Temporary staging directory was not deleted."

    checksums_after = verify_shared_checksums(root)
    assert checksums_before == checksums_after

    live_proposals_after = _sha256_or_none(live_proposals_path)
    live_actions_after = _sha256_or_none(live_actions_path)
    live_audit_after = _sha256_or_none(live_audit_path)
    assert live_proposals_before == live_proposals_after, "Live proposals file changed!"
    assert live_actions_before == live_actions_after, "Live actions file changed!"
    assert live_audit_before == live_audit_after, "Live audit file changed!"

    return {
        "executed_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "approved_for_temporary_tests_by": approver,
        "scope": "disposable_local_sqlite_temporary_tests_only",
        "temporary_staging_deleted": sandbox_deleted,
        "live_proposals_modified": False,
        "live_audit_modified": False,
        "shared_input_files_verified_before": len(checksums_before),
        "shared_input_files_verified_after": len(checksums_after),
        "raw_and_shared_inputs_unchanged": True,
        "inc01_partial_load_replay": {
            "action_type": inc01_gate["action_type"],
            "source_rows": len(source),
            "initial_loaded_rows": seeded["after_rows"],
            "rollback_triggered": rollback_triggered,
            "rows_after_rollback": after_rollback,
            "recovered_inserted_rows": recovered["inserted_rows"],
            "after_recovery_rows": recovered["after_rows"],
            "idempotent_replay_inserted_rows": replayed["inserted_rows"],
        },
        "inc02_duplicate_batch": {
            "action_type": inc02_gate["action_type"],
            "batch_id": batch_id,
            "input_rows": dup_first["input_rows"],
            "unique_rows": dup_first["unique_input_rows"],
            "duplicate_input_rows": dup_first["duplicate_input_rows"],
            "after_first_load_rows": dup_first["after_rows"],
            "idempotent_replay_inserted_rows": dup_second["inserted_rows"],
        },
        "inc05_late_arrivals_backfill": {
            "action_type": inc05_gate["action_type"],
            "watermark": watermark,
            "candidate_rows": len(late_rows),
            "first_backfill_inserted_rows": late_first["inserted_rows"],
            "idempotent_replay_inserted_rows": late_second["inserted_rows"],
            "published": False,
            "watermark_advanced": False,
        },
        "inc04_schema_mapping_allowlist_guard": {
            "blocked_even_when_approved": inc04_blocked,
            "reason": inc04_block_reason,
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run disposable local SQLite recovery tests for Member 2 without modifying live proposals."
    )
    parser.add_argument(
        "--approve-temporary-tests",
        required=True,
        metavar="APPROVER",
        help="Explicit authorization strictly for disposable temporary local SQLite tests.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("reports/member2/temporary_test_results.json"),
        help="Output JSON report path (default: reports/member2/temporary_test_results.json).",
    )
    args = parser.parse_args(argv)
    result = run_temporary_checks(ROOT, args.approve_temporary_tests)
    out_path = args.output if args.output.is_absolute() else ROOT / args.output
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print("TEMPORARY STAGING CHECK PASSED")
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
