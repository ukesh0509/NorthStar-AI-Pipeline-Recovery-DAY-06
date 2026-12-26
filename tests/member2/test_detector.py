"""Acceptance-style tests for Member 2 using the shared test oracles.

Run from the dataset root:
    python -m unittest discover -s tests/member2 -v
"""
from __future__ import annotations

import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from member2_reliability.detector import analyze_all, analyze_one, order_net_amount, write_reports
from src.ingestion import inspect_schema, load_config, read_csv, read_json, verify_shared_checksums

DATA_ROOT = Path(__file__).resolve().parents[2]
ORACLE_DIR = DATA_ROOT / "tests/oracles"


def oracle(incident_id: str) -> dict:
    path = ORACLE_DIR / f"{incident_id}_expected.json"
    return json.loads(path.read_text(encoding="utf-8"))


class Member2IncidentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.reports = {report["incident_id"]: report for report in analyze_all(DATA_ROOT)}

    def test_all_six_incidents_are_detected(self) -> None:
        self.assertEqual(set(self.reports), {f"INC-0{i}" for i in range(1, 7)})
        for report in self.reports.values():
            self.assertEqual(report["status"], "DETECTED")
            self.assertTrue(report["rule_id"].startswith("RULE-"))
            self.assertTrue(report["evidence_refs"])
            self.assertIn(report["severity"], {"CRITICAL", "HIGH", "MEDIUM", "LOW"})
            self.assertIn("metrics", report)
            self.assertIn("business_impact", report)

    def test_inc01_partial_load(self) -> None:
        result = self.reports["INC-01"]
        expected = oracle("INC-01")
        self.assertEqual(result["metrics"]["source_rows"], expected["source_rows"])
        self.assertEqual(result["metrics"]["loaded_rows"], expected["loaded_rows"])
        self.assertEqual(result["metrics"]["missing_order_count"], expected["unconfirmed_rows"])
        self.assertTrue(result["metrics"]["fixture_matches_detected_missing_set"])

    def test_inc02_duplicate_retry(self) -> None:
        result = self.reports["INC-02"]["metrics"]
        expected = oracle("INC-02")
        self.assertEqual(result["input_rows"], expected["input_rows"])
        self.assertEqual(result["unique_order_ids"], expected["unique_order_ids"])
        self.assertEqual(result["duplicate_order_count"], expected["duplicate_rows"])
        self.assertEqual(result["business_key"], ["order_id"])

    def test_inc03_payment_reconciliation(self) -> None:
        result = self.reports["INC-03"]["metrics"]
        expected = oracle("INC-03")
        self.assertEqual(result["paid_orders"], expected["paid_orders"])
        self.assertEqual(result["payment_rows_total"], expected["payment_rows_total"])
        self.assertEqual(result["successful_payment_rows"], expected["successful_payment_rows"])
        self.assertEqual(result["successful_unique_order_refs"], expected["successful_unique_order_refs"])
        self.assertEqual(result["missing_successful_payment_refs"], expected["missing_successful_payment_refs"])
        self.assertEqual(result["duplicate_successful_payment_rows"], expected["duplicate_successful_payment_rows"])
        self.assertEqual(result["mismatched_amount_refs"], expected["mismatched_amount_refs"])
        self.assertEqual(result["matched_order_amount_difference"], "12.50")
        self.assertEqual(result["payment_amount_difference_successful_minus_expected"], str(expected["net_variance_successful_amounts_minus_expected_paid_amount"]))

    def test_inc04_schema_drift(self) -> None:
        result = self.reports["INC-04"]["metrics"]
        expected = oracle("INC-04")
        self.assertEqual(result["missing_expected_fields"], expected["removed_expected_field"])
        self.assertEqual(result["added_source_fields"], expected["added_source_field"])
        self.assertEqual(result["type_changed_fields"], expected["type_changed_fields"])
        self.assertTrue(result["possible_rename_detected"])

    def test_inc05_late_arrivals(self) -> None:
        result = self.reports["INC-05"]["metrics"]
        expected = oracle("INC-05")
        self.assertEqual(result["late_arrival_records"], expected["late_arrival_records"])
        self.assertEqual(result["event_dates_before_watermark"], expected["event_dates_before_watermark"])
        self.assertEqual(result["arrival_after_watermark"], expected["arrival_after_watermark"])

    def test_inc06_quality_breach(self) -> None:
        result = self.reports["INC-06"]["metrics"]
        expected = oracle("INC-06")
        self.assertEqual(result["input_rows"], expected["input_rows"])
        self.assertEqual(result["invalid_rows_total"], expected["invalid_rows_total"])
        self.assertEqual(result["valid_rows"], expected["valid_rows"])
        self.assertEqual(result["invalid_order_dates"], expected["invalid_order_dates"])
        self.assertEqual(result["missing_customer_keys"], expected["missing_customer_keys"])
        self.assertEqual(result["missing_product_keys"], expected["missing_product_keys"])
        self.assertEqual(result["negative_quantities"], expected["negative_quantities"])

    def test_single_incident_mode(self) -> None:
        result = analyze_one(DATA_ROOT, "INC-03")
        self.assertEqual(result["incident_id"], "INC-03")

    def test_member1_ingestion_integration(self) -> None:
        cfg = load_config(DATA_ROOT)
        contract = read_json(DATA_ROOT / cfg["source_paths"]["schema_contract"])
        drift_csv = DATA_ROOT / "data/scenarios/INC-04_Schema_Drift/source_schema_drift.csv"
        declared = read_json(DATA_ROOT / "data/scenarios/INC-04_Schema_Drift/source_schema.json")
        m1_drift = inspect_schema(drift_csv, contract["tables"]["orders_batch.csv"], declared=declared)
        m2_inc04 = self.reports["INC-04"]["metrics"]
        self.assertEqual(m2_inc04["missing_expected_fields"], m1_drift["missing_fields"])
        self.assertEqual(m2_inc04["added_source_fields"], m1_drift["added_fields"])
        self.assertEqual(m2_inc04["type_changed_fields"], m1_drift["type_changed_fields"])
        self.assertFalse(m2_inc04["member1_schema_check"]["compatible"])
        self.assertIn(f"{cfg['source_paths']['pipeline_runs']}#run_id=RUN-INC-04", self.reports["INC-04"]["evidence_refs"])

    def test_inc03_decimal_exactness_and_variance_breakdown(self) -> None:
        _, orders = read_csv(DATA_ROOT / "data/scenarios/INC-03_Payment_Mismatch/orders_batch.csv")
        _, payments = read_csv(DATA_ROOT / "data/scenarios/INC-03_Payment_Mismatch/payments_batch.csv")
        expected_total = sum((order_net_amount(r) for r in orders), Decimal("0")).quantize(Decimal("0.01"))
        success_total = sum(
            (Decimal(r["amount"]) for r in payments if r["payment_status"] == "SUCCESS"),
            Decimal("0"),
        ).quantize(Decimal("0.01"))
        metrics = self.reports["INC-03"]["metrics"]
        self.assertEqual(str(expected_total), "185171.38")
        self.assertEqual(str(success_total), "177117.55")
        self.assertEqual(metrics["expected_paid_amount_total"], "185171.38")
        self.assertEqual(metrics["successful_payment_amount_total_including_duplicates"], "177117.55")
        self.assertEqual(metrics["payment_amount_difference_successful_minus_expected"], "-8053.83")
        self.assertEqual(metrics["matched_order_amount_difference"], "12.50")
        self.assertEqual(len(metrics["mismatched_order_ids"]), 5)

    def test_all_six_severities_and_policy_basis(self) -> None:
        expected_severities = {
            "INC-01": "CRITICAL",
            "INC-02": "CRITICAL",
            "INC-03": "HIGH",
            "INC-04": "CRITICAL",
            "INC-05": "CRITICAL",
            "INC-06": "HIGH",
        }
        for inc_id, expected_sev in expected_severities.items():
            report = self.reports[inc_id]
            self.assertEqual(report["severity"], expected_sev, inc_id)
            basis = report["severity_basis"]
            self.assertGreater(basis["affected_count"], 0)
            self.assertGreater(basis["scope_count"], 0)
            self.assertTrue(basis["severity_reason"])

    def test_idempotent_repeated_detection_and_checksums(self) -> None:
        hashes_before = verify_shared_checksums(DATA_ROOT)
        second_run = analyze_all(DATA_ROOT)
        with tempfile.TemporaryDirectory() as tmp:
            out_a = Path(tmp) / "run_a"
            out_b = Path(tmp) / "run_b"
            write_reports(list(self.reports.values()), out_a)
            write_reports(second_run, out_b)
            self.assertEqual(
                (out_a / "incident_results.json").read_text(encoding="utf-8"),
                (out_b / "incident_results.json").read_text(encoding="utf-8"),
            )
            self.assertEqual(
                (out_a / "incident_metrics.json").read_text(encoding="utf-8"),
                (out_b / "incident_metrics.json").read_text(encoding="utf-8"),
            )
            self.assertEqual(
                (out_a / "incident_summary.csv").read_text(encoding="utf-8"),
                (out_b / "incident_summary.csv").read_text(encoding="utf-8"),
            )
        hashes_after = verify_shared_checksums(DATA_ROOT)
        self.assertEqual(hashes_before, hashes_after)

    def test_inc05_watermark_and_cutoff_fields(self) -> None:
        metrics = self.reports["INC-05"]["metrics"]
        self.assertEqual(metrics["input_arrival_records"], 20)
        self.assertEqual(metrics["late_arrival_records"], 20)
        self.assertEqual(metrics["event_dates_before_watermark"], 20)
        self.assertEqual(metrics["arrival_after_cutoff"], 20)
        self.assertEqual(metrics["last_successful_watermark"], "2026-12-25T23:59:59Z")
        self.assertEqual(metrics["arrival_cutoff"], "2026-12-26T00:00:00Z")


if __name__ == "__main__":
    unittest.main()
