import hashlib, json, sys
from pathlib import Path
import jsonschema, pytest
ROOT = Path(__file__).parents[1]
sys.path.insert(0, str(ROOT))
import approval_workflow as aw, recovery_simulator as sim
from recovery_planner import plan
from verification import verify
from incident_adapter import load_incidents

@pytest.fixture(autouse=True)
def tmp(tmp_path, monkeypatch):
    monkeypatch.setenv("RECOVERY_DIR", str(tmp_path))

def approved(inc, ok=True):
    a = aw.request(inc, f"{inc}-A2", "b"); aw.decide(a, "tester", ok); return a

def hashes():
    return {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in (ROOT / "data").rglob("*") if p.is_file() and "recovery" not in p.parts}

def test_plans_match_contract():
    schema = json.loads((ROOT / "contracts" / "recovery_action.schema.json").read_text())
    for n in range(1, 7):
        for a in plan(f"INC-0{n}"):
            jsonschema.validate(a, schema)

def test_metrics():
    m = {i["incident_id"]: i for i in load_incidents()[0]}
    assert [m[f"INC-0{n}"]["affected_records"] for n in (1, 2, 5, 6)] == [180, 500, 20, 30]
    assert m["INC-03"]["metrics"] == {"missing_payment_refs": 30, "duplicate_payment_rows": 10, "amount_mismatches": 5, "mismatch_variance": 12.5}

@pytest.mark.parametrize("inc,total", [("INC-01", 500), ("INC-02", 500), ("INC-05", 20), ("INC-06", 470)])
def test_recovery_repeatable_and_raw_unchanged(inc, total):
    before = hashes()
    for _ in range(2):
        r = sim.execute(approved(inc))
        assert r["recovery_status"] == "RESOLVED" and r["after_metrics"]["total"] == total
    assert hashes() == before
    assert aw.history().iloc[-1].after_metrics

def test_pending_rejected_and_reused_are_blocked():
    used = approved("INC-02"); sim.execute(used)
    for a in (aw.request("INC-02", "INC-02-A2", "b"), approved("INC-02", False), used):
        with pytest.raises(PermissionError):
            sim.execute(a)

def test_unresolved_statuses():
    assert verify("INC-02", "a", {}, {}, {"x": False})["recovery_status"] == "STILL_OPEN"
    assert verify("INC-02", "a", {}, {}, {"x": True, "y": False})["recovery_status"] == "PARTIALLY_RESOLVED"

def test_dashboard_runs_without_ai():
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    assert not at.exception
