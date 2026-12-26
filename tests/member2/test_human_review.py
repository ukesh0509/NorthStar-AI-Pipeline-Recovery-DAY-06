"""Tests for the human approval/rejection gate.

These tests use temporary proposal/audit files so no real review decision is
written into the shared demo outputs.
"""
from __future__ import annotations

import csv
import json
import re
import tempfile
import unittest
from pathlib import Path

from member2_reliability.detector import analyze_all
from member2_reliability.human_review import ReviewError, record_human_decision, require_approved_proposal
from member2_reliability.proposals import write_proposals

DATA_ROOT = Path(__file__).resolve().parents[2]


class HumanReviewTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        self.proposals_path = self.root / "recovery_proposals.json"
        self.audit_path = self.root / "human_approval_audit.csv"
        self.actions_path = self.root / "recovery_actions.json"
        self.reports = analyze_all(DATA_ROOT)
        write_proposals(self.reports, self.proposals_path, self.actions_path)

    def tearDown(self) -> None:
        self.temp_dir.cleanup()

    def test_all_proposals_start_pending_and_require_approval(self) -> None:
        proposals = json.loads(self.proposals_path.read_text(encoding="utf-8"))
        self.assertEqual(len(proposals), 6)
        self.assertTrue(all(item["approval_status"] == "PENDING" for item in proposals))
        self.assertTrue(all(item["requires_human_approval"] is True for item in proposals))
        actions = json.loads(self.actions_path.read_text(encoding="utf-8"))
        self.assertEqual(len(actions), 6)
        self.assertTrue(all(item["action_status"] == "PROPOSED" for item in actions))
        self.assertEqual(set(actions[0]), {
            "action_id", "incident_id", "purpose", "preconditions", "expected_result",
            "risk", "rollback_or_containment", "requires_human_approval", "action_status",
        })
        with self.assertRaisesRegex(ReviewError, "Recovery blocked"):
            require_approved_proposal(self.proposals_path, "INC-01")

    def test_approval_records_audit_but_does_not_execute(self) -> None:
        result = record_human_decision(
            self.proposals_path,
            self.audit_path,
            incident_id="INC-01",
            decision="APPROVE",
            approver="Siddiq",
            approver_role="Reliability Engineer",
            reason="Confirmed target comparison and accepted temporary-target replay plan.",
        )
        self.assertEqual(result["approval_status"], "APPROVED")
        self.assertEqual(result["execution_status"], "NOT_EXECUTED")
        proposal = require_approved_proposal(self.proposals_path, "INC-01")
        self.assertEqual(proposal["reviewed_by"], "Siddiq")
        self.assertEqual(proposal["reviewer_role"], "Reliability Engineer")
        with self.audit_path.open(newline="", encoding="utf-8") as handle:
            audit_rows = list(csv.DictReader(handle))
        self.assertEqual(len(audit_rows), 1)
        self.assertEqual(audit_rows[0]["decision"], "APPROVED")
        self.assertEqual(audit_rows[0]["execution_status"], "NOT_EXECUTED")
        self.assertIn('"source_rows": 500', audit_rows[0]["metrics_before_json"])
        actions = json.loads(self.actions_path.read_text(encoding="utf-8"))
        action = next(item for item in actions if item["incident_id"] == "INC-01")
        self.assertEqual(action["action_status"], "APPROVED")

    def test_rejection_blocks_recovery(self) -> None:
        record_human_decision(
            self.proposals_path,
            self.audit_path,
            incident_id="INC-02",
            decision="REJECT",
            approver="Reviewer",
            approver_role="Data Owner",
            reason="Duplicate row policy needs confirmation.",
        )
        with self.assertRaisesRegex(ReviewError, "REJECTED"):
            require_approved_proposal(self.proposals_path, "INC-02")
        actions = json.loads(self.actions_path.read_text(encoding="utf-8"))
        action = next(item for item in actions if item["incident_id"] == "INC-02")
        self.assertEqual(action["action_status"], "REJECTED")

    def test_second_decision_is_rejected(self) -> None:
        kwargs = dict(
            incident_id="INC-03", decision="APPROVE", approver="Reviewer",
            approver_role="Lead", reason="Review completed.",
        )
        record_human_decision(self.proposals_path, self.audit_path, **kwargs)
        with self.assertRaisesRegex(ReviewError, "already reviewed"):
            record_human_decision(self.proposals_path, self.audit_path, **kwargs)

    def test_missing_reason_or_approver_is_rejected(self) -> None:
        common = dict(incident_id="INC-04", decision="APPROVE", approver="Reviewer")
        with self.assertRaisesRegex(ReviewError, "reason is required"):
            record_human_decision(self.proposals_path, self.audit_path, reason="", **common)
        with self.assertRaisesRegex(ReviewError, "identity is required"):
            record_human_decision(
                self.proposals_path, self.audit_path, incident_id="INC-05",
                decision="APPROVE", approver="", reason="A reason",
            )


    def test_changed_evidence_invalidates_previous_approval(self) -> None:
        record_human_decision(
            self.proposals_path,
            self.audit_path,
            incident_id="INC-01",
            decision="APPROVE",
            approver="Reviewer",
            approver_role="Reliability Lead",
            reason="Approved against the current evidence snapshot.",
        )
        changed_reports = [dict(report) for report in self.reports]
        changed_report = next(report for report in changed_reports if report["incident_id"] == "INC-01")
        changed_report["metrics"] = dict(changed_report["metrics"])
        changed_report["metrics"]["loaded_rows"] += 1
        write_proposals(changed_reports, self.proposals_path, self.actions_path)

        refreshed = json.loads(self.proposals_path.read_text(encoding="utf-8"))
        proposal = next(item for item in refreshed if item["incident_id"] == "INC-01")
        self.assertEqual(proposal["approval_status"], "PENDING")
        self.assertIn("prior_review_invalidated", proposal)
        with self.assertRaisesRegex(ReviewError, "Recovery blocked"):
            require_approved_proposal(self.proposals_path, "INC-01")

    def test_detection_does_not_reset_existing_approval(self) -> None:
        record_human_decision(
            self.proposals_path,
            self.audit_path,
            incident_id="INC-06",
            decision="APPROVE",
            approver="Reviewer",
            approver_role="QA Lead",
            reason="Quality defect categories reviewed.",
        )
        write_proposals(self.reports, self.proposals_path, self.actions_path)
        proposal = require_approved_proposal(self.proposals_path, "INC-06")
        self.assertEqual(proposal["approval_status"], "APPROVED")
        self.assertEqual(proposal["reviewed_by"], "Reviewer")

    def test_allowlist_metadata_matches_pipeline_config(self) -> None:
        cfg = json.loads((DATA_ROOT / "config/pipeline_config.json").read_text(encoding="utf-8"))
        allowed = set(cfg["allowed_recovery_operations"])
        proposals = json.loads(self.proposals_path.read_text(encoding="utf-8"))
        by_id = {p["incident_id"]: p for p in proposals}
        for inc_id in ("INC-01", "INC-02", "INC-03", "INC-05", "INC-06"):
            self.assertTrue(by_id[inc_id]["allowlisted"], inc_id)
            self.assertEqual(by_id[inc_id]["allowlist_status"], "ALLOWED")
            self.assertIn(by_id[inc_id]["action_type"], allowed)
        self.assertFalse(by_id["INC-04"]["allowlisted"])
        self.assertEqual(by_id["INC-04"]["allowlist_status"], "BLOCKED_NOT_ALLOWLISTED")
        self.assertNotIn(by_id["INC-04"]["action_type"], allowed)

    def test_inc04_blocked_by_config_allowlist_even_if_approved(self) -> None:
        record_human_decision(
            self.proposals_path,
            self.audit_path,
            incident_id="INC-04",
            decision="APPROVE",
            approver="Reviewer",
            approver_role="Schema Owner",
            reason="Attempting temporary test to confirm allowlist guard blocks execution.",
        )
        with self.assertRaisesRegex(ReviewError, "not authorized by allowed_recovery_operations"):
            require_approved_proposal(
                self.proposals_path,
                "INC-04",
                config_path=DATA_ROOT / "config/pipeline_config.json",
            )

    def test_stale_evidence_fingerprint_rejected_by_gate(self) -> None:
        record_human_decision(
            self.proposals_path,
            self.audit_path,
            incident_id="INC-01",
            decision="APPROVE",
            approver="Reviewer",
            approver_role="Reliability Lead",
            reason="Approved against original snapshot.",
        )
        with self.assertRaisesRegex(ReviewError, "fingerprint changed"):
            require_approved_proposal(
                self.proposals_path,
                "INC-01",
                config_path=DATA_ROOT / "config/pipeline_config.json",
                expected_fingerprint="0" * 64,
            )

    def test_missing_proposal_file_and_unknown_incident_blocked(self) -> None:
        with self.assertRaisesRegex(ReviewError, "not found"):
            require_approved_proposal(self.root / "does_not_exist.json", "INC-01")
        with self.assertRaisesRegex(ReviewError, "No proposal found"):
            require_approved_proposal(self.proposals_path, "INC-99")

    def test_recovery_actions_conform_to_json_contract(self) -> None:
        schema = json.loads((DATA_ROOT / "contracts/recovery_action.schema.json").read_text(encoding="utf-8"))
        actions = json.loads(self.actions_path.read_text(encoding="utf-8"))
        required = set(schema["required"])
        allowed_keys = set(schema["properties"])
        status_enum = set(schema["properties"]["action_status"]["enum"])
        pattern = re.compile(schema["properties"]["incident_id"]["pattern"])
        self.assertEqual(len(actions), 6)
        for action in actions:
            self.assertTrue(required.issubset(action.keys()))
            self.assertTrue(set(action.keys()).issubset(allowed_keys))
            self.assertRegex(action["incident_id"], pattern)
            self.assertIs(action["requires_human_approval"], True)
            self.assertIn(action["action_status"], status_enum)
            self.assertIsInstance(action["preconditions"], list)


if __name__ == "__main__":
    unittest.main()
