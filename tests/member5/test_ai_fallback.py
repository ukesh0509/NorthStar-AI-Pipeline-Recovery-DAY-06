"""Member 5: AI Unavailable / Fallback Mode tests (Mandatory Acceptance Test 7)."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from member2_reliability.detector import analyze_all
from member3_ai.diagnosis import diagnose, require_all_incidents, validate_report


def _load_member2_inputs():
    m2_path = ROOT / "reports" / "member2" / "incident_results.json"
    if m2_path.is_file():
        return require_all_incidents(json.loads(m2_path.read_text(encoding="utf-8-sig")))
    return require_all_incidents(analyze_all(ROOT))


def test_acceptance_07_ai_unavailable_fallback_preserves_determinism():
    """Acceptance Test 7: When AI service fails or is absent, deterministic detection and fallback diagnosis work."""
    schema = json.loads((ROOT / "contracts" / "incident_report.schema.json").read_text(encoding="utf-8-sig"))
    config = json.loads((ROOT / "config" / "pipeline_config.json").read_text(encoding="utf-8-sig"))
    sources = _load_member2_inputs()

    def broken_provider(_evidence):
        raise ConnectionError("AI service offline")

    for src in sources:
        report, status = diagnose(src, schema, config, broken_provider)
        assert status["mode"] == "FALLBACK"
        assert status["execution_status"] == "NOT_EXECUTED"
        assert "ConnectionError" in status["reason"]
        assert validate_report(report, src, schema) is True
        assert report["evidence_refs"] == src["evidence_refs"]
        assert report["summary"] == src["summary"]


def test_acceptance_07_ai_unsafe_and_numeric_override_rejected():
    """Acceptance Test 7 & 8: Unsafe AI commands or numeric overrides fall back to deterministic output."""
    schema = json.loads((ROOT / "contracts" / "incident_report.schema.json").read_text(encoding="utf-8-sig"))
    config = json.loads((ROOT / "config" / "pipeline_config.json").read_text(encoding="utf-8-sig"))
    src = _load_member2_inputs()[0]

    # Unsafe shell/SQL command suggestion
    report_unsafe, status_unsafe = diagnose(
        src, schema, config, lambda _: {"likely_cause": "Run DROP TABLE orders;", "confidence": "HIGH"}
    )
    assert status_unsafe["mode"] == "FALLBACK"
    assert validate_report(report_unsafe, src, schema) is True

    # Attempted numeric override in hypothesis
    report_num, status_num = diagnose(
        src, schema, config, lambda _: {"likely_cause": "999 rows failed", "confidence": "HIGH"}
    )
    assert status_num["mode"] == "FALLBACK"
    assert report_num["summary"] == src["summary"]


def test_acceptance_07_dashboard_renders_without_ai_reports(tmp_path, monkeypatch):
    """Acceptance Test 7: Streamlit dashboard renders cleanly even when AI reports are unavailable."""
    from streamlit.testing.v1 import AppTest

    monkeypatch.setenv("RECOVERY_DIR", str(tmp_path))
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=60).run()
    assert not at.exception
