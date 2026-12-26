"""Member 5: Incident test suite covering all six incidents and Mandatory Acceptance Tests 1-5."""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from incident_adapter import load_incidents
from member2_reliability.detector import analyze_all
from member2_reliability.human_review import ReviewError, require_approved_proposal
from recovery_planner import SIMULATED

ORACLES_DIR = ROOT / "tests" / "oracles"


def _load_oracle(inc_id: str) -> dict:
    return json.loads((ORACLES_DIR / f"{inc_id}_expected.json").read_text(encoding="utf-8"))


def test_all_six_incidents_detected_and_match_oracles():
    """Verify deterministic detection across INC-01..INC-06 against oracle expectations."""
    m2_results = {r["incident_id"]: r for r in analyze_all(ROOT)}
    adapter_results = {r["incident_id"]: r for r in load_incidents()[0]}

    assert set(m2_results.keys()) == {f"INC-0{i}" for i in range(1, 7)}
    assert set(adapter_results.keys()) == {f"INC-0{i}" for i in range(1, 7)}

    # INC-01: Partial pipeline load (Acceptance Test 2)
    o1 = _load_oracle("INC-01")
    assert m2_results["INC-01"]["metrics"]["source_rows"] == o1["source_rows"]
    assert m2_results["INC-01"]["metrics"]["loaded_rows"] == o1["loaded_rows"]
    assert m2_results["INC-01"]["metrics"]["missing_order_count"] == o1["unconfirmed_rows"]
    assert adapter_results["INC-01"]["affected_records"] == o1["unconfirmed_rows"]

    # INC-02: Duplicate batch after retry (Acceptance Test 1)
    o2 = _load_oracle("INC-02")
    assert m2_results["INC-02"]["metrics"]["input_rows"] == o2["input_rows"]
    assert m2_results["INC-02"]["metrics"]["unique_order_ids"] == o2["unique_order_ids"]
    assert m2_results["INC-02"]["metrics"]["duplicate_order_count"] == o2["duplicate_rows"]
    assert adapter_results["INC-02"]["affected_records"] == o2["duplicate_rows"]

    # INC-03: Payment reconciliation mismatch (Acceptance Test 4)
    o3 = _load_oracle("INC-03")
    m3 = m2_results["INC-03"]["metrics"]
    assert m3["paid_orders"] == o3["paid_orders"]
    assert m3["successful_payment_rows"] == o3["successful_payment_rows"]
    assert m3["missing_successful_payment_refs"] == o3["missing_successful_payment_refs"]
    assert m3["duplicate_successful_payment_rows"] == o3["duplicate_successful_payment_rows"]
    assert m3["mismatched_amount_refs"] == o3["mismatched_amount_refs"]
    assert float(m3["matched_order_amount_difference"]) == o3["matched_unique_amount_variance_for_five_mismatches"]
    assert float(m3["payment_amount_difference_successful_minus_expected"]) == o3["net_variance_successful_amounts_minus_expected_paid_amount"]

    # INC-04: Schema drift (Acceptance Test 3)
    o4 = _load_oracle("INC-04")
    m4 = m2_results["INC-04"]["metrics"]
    assert m4["missing_expected_fields"] == o4["removed_expected_field"]
    assert m4["added_source_fields"] == o4["added_source_field"]
    assert m4["type_changed_fields"] == o4["type_changed_fields"]

    # INC-05: Late-arriving data (Acceptance Test 5)
    o5 = _load_oracle("INC-05")
    m5 = m2_results["INC-05"]["metrics"]
    assert m5["late_arrival_records"] == o5["late_arrival_records"]
    assert m5["event_dates_before_watermark"] == o5["event_dates_before_watermark"]
    assert adapter_results["INC-05"]["affected_records"] == o5["late_arrival_records"]

    # INC-06: Data-quality threshold breach
    o6 = _load_oracle("INC-06")
    m6 = m2_results["INC-06"]["metrics"]
    assert m6["input_rows"] == o6["input_rows"]
    assert m6["invalid_rows_total"] == o6["invalid_rows_total"]
    assert m6["valid_rows"] == o6["valid_rows"]
    assert m6["invalid_order_dates"] == o6["invalid_order_dates"]
    assert m6["missing_customer_keys"] == o6["missing_customer_keys"]
    assert m6["missing_product_keys"] == o6["missing_product_keys"]
    assert m6["negative_quantities"] == o6["negative_quantities"]


def test_acceptance_03_schema_drift_blocks_execution():
    """Acceptance Test 3: Schema drift is detected and blocked from unapproved execution."""
    assert "INC-04-A2" not in SIMULATED
    proposals_path = ROOT / "reports" / "member2" / "recovery_proposals.json"
    with pytest.raises(ReviewError):
        require_approved_proposal(proposals_path, "INC-04")
