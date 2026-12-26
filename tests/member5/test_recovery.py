"""Member 5: Recovery, Approval Gate, Audit Trail (A5), and Scorecard (A8) tests.

Covers Mandatory Acceptance Tests 1, 2, 5, 6, and 8.
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

import approval_workflow as aw
import recovery_simulator as sim
from recovery_scorecard import (
    build_scorecard,
    compute_raw_data_hashes,
    run_approved_simulations_and_scorecard,
    summarize_audit_log,
)
from verification import verify


@pytest.fixture(autouse=True)
def isolated_recovery_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("RECOVERY_DIR", str(tmp_path))
    return tmp_path


def _approve_and_run(inc_id: str, approver: str = "Charan (Member 5 QA)") -> dict:
    aid = aw.request(inc_id, f"{inc_id}-A2", sim.BATCH[inc_id])
    aw.decide(aid, approver, True)
    return sim.execute(aid)


def test_acceptance_01_idempotent_duplicate_recovery():
    """Acceptance Test 1: Replaying/deduplicating INC-02 yields 500 unique keys and 0 duplicates twice."""
    r1 = _approve_and_run("INC-02")
    r2 = _approve_and_run("INC-02")
    for res in (r1, r2):
        assert res["recovery_status"] == "RESOLVED"
        assert res["before_metrics"]["total"] == 1000
        assert res["before_metrics"]["duplicates"] == 500
        assert res["after_metrics"]["total"] == 500
        assert res["after_metrics"]["unique_keys"] == 500
        assert res["after_metrics"]["duplicates"] == 0


def test_acceptance_02_partial_load_safe_restart():
    """Acceptance Test 2: INC-01 replays only unconfirmed 180 rows into staging to reach 500 unique keys."""
    res = _approve_and_run("INC-01")
    assert res["recovery_status"] == "RESOLVED"
    assert res["before_metrics"]["total"] == 320
    assert res["after_metrics"]["total"] == 500
    assert res["after_metrics"]["unique_keys"] == 500
    assert res["after_metrics"]["duplicates"] == 0


def test_acceptance_05_late_arrival_watermark_backfill():
    """Acceptance Test 5: INC-05 backfills 20 late-arriving rows into isolated staging without duplicates."""
    res = _approve_and_run("INC-05")
    assert res["recovery_status"] == "RESOLVED"
    assert res["after_metrics"]["total"] == 20
    assert res["after_metrics"]["unique_keys"] == 20
    assert res["after_metrics"]["invalid"] == 0
    assert "not_already_in_baseline" in res["checks_passed"]


def test_acceptance_06_post_recovery_checks_and_raw_unchanged():
    """Acceptance Test 6: Before/after verification for all 4 simulations preserves raw input hashes."""
    before_hashes = compute_raw_data_hashes()
    results = {inc: _approve_and_run(inc) for inc in ("INC-01", "INC-02", "INC-05", "INC-06")}
    after_hashes = compute_raw_data_hashes()

    assert before_hashes == after_hashes
    assert all(r["recovery_status"] == "RESOLVED" for r in results.values())
    assert results["INC-06"]["after_metrics"]["total"] == 470
    assert results["INC-06"]["after_metrics"]["quarantined"] == 30


def test_acceptance_08_human_approval_gate_and_audit_trail(tmp_path):
    """Acceptance Test 8 & A5: Unapproved/rejected/blank-approver actions are blocked and logged."""
    pending_id = aw.request("INC-02", "INC-02-A2", sim.BATCH["INC-02"])
    with pytest.raises(PermissionError):
        sim.execute(pending_id)

    with pytest.raises(ValueError):
        aw.decide(pending_id, "   ", True)

    aw.decide(pending_id, "Charan (Reviewer)", False)
    with pytest.raises(PermissionError):
        sim.execute(pending_id)

    # Non-allowlisted / unsimulated incident INC-04 cannot be executed via simulator.
    inc04_id = aw.request("INC-04", "INC-04-A2", "INC-04_Schema_Drift")
    aw.decide(inc04_id, "Charan (Reviewer)", True)
    with pytest.raises(PermissionError):
        sim.execute(inc04_id)

    hist = aw.history()
    assert not hist.empty
    assert set(["approval_id", "incident_id", "action_id", "approver", "decision", "status", "timestamp"]).issubset(hist.columns)
    assert "REJECTED" in set(hist["status"])


def test_a8_recovery_effectiveness_scorecard(tmp_path):
    """A8: Scorecard compares pre/post failed counts, rejected rows, variance, and status."""
    payload = run_approved_simulations_and_scorecard(output_dir=tmp_path, approver="Charan (QA)")
    assert payload["raw_data_unchanged"] is True
    assert payload["audit_summary"]["approved_executions"] == 4
    assert payload["audit_summary"]["rejected_requests"] == 1

    by_inc = {row["incident_id"]: row for row in payload["scorecard"]}
    assert set(by_inc.keys()) == {f"INC-0{i}" for i in range(1, 7)}

    assert by_inc["INC-01"]["post_status"] == "RESOLVED"
    assert by_inc["INC-01"]["pre_failed_count"] == 180
    assert by_inc["INC-01"]["post_failed_count"] == 0

    assert by_inc["INC-02"]["post_status"] == "RESOLVED"
    assert by_inc["INC-02"]["pre_duplicate_count"] == 500
    assert by_inc["INC-02"]["post_duplicate_count"] == 0

    assert by_inc["INC-03"]["post_status"] == "STILL_OPEN"
    assert by_inc["INC-03"]["pre_reconciliation_variance"] == 12.5

    assert by_inc["INC-04"]["post_status"] == "STILL_OPEN"
    assert by_inc["INC-05"]["post_status"] == "RESOLVED"

    assert by_inc["INC-06"]["post_status"] == "RESOLVED"
    assert by_inc["INC-06"]["post_rejected_rows"] == 30
    assert by_inc["INC-06"]["post_failed_count"] == 0

    assert (tmp_path / "effectiveness_scorecard.csv").exists()
    assert (tmp_path / "effectiveness_scorecard.json").exists()
    assert (tmp_path / "audit_log.csv").exists()


def test_scorecard_partially_resolved_status():
    """Verify PARTIALLY_RESOLVED is surfaced when some checks pass and some fail."""
    partial = verify("INC-02", "INC-02-A2", {"duplicates": 500}, {"duplicates": 10, "invalid": 0}, {"dedup_started": True, "zero_dups": False})
    rows = build_scorecard(verification_results={"INC-02": partial})
    inc02 = next(r for r in rows if r["incident_id"] == "INC-02")
    assert inc02["post_status"] == "PARTIALLY_RESOLVED"
