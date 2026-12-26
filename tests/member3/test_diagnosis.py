import copy
import json
import unittest
from pathlib import Path
from member3_ai.diagnosis import diagnose, validate_report, require_all_incidents
from run_member3 import input_path, ROOT, run

class Member3Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.schema = json.loads((ROOT / "contracts/incident_report.schema.json").read_text(encoding="utf-8-sig"))
        cls.config = json.loads((ROOT / "config/pipeline_config.json").read_text(encoding="utf-8-sig"))
        cls.rows = require_all_incidents(json.loads(input_path().read_text(encoding="utf-8-sig")))
    def test_01_all_six(self):
        for source in self.rows:
            with self.subTest(incident=source["incident_id"]):
                r, mode = diagnose(source, self.schema, self.config)
                self.assertTrue(validate_report(r, source, self.schema))
                self.assertEqual(mode["mode"], "FALLBACK")
                self.assertEqual(mode["execution_status"], "NOT_EXECUTED")
    def test_02_no_mutation(self):
        before = copy.deepcopy(self.rows)
        for s in self.rows:
            diagnose(s, self.schema, self.config)
        self.assertEqual(self.rows, before)
    def test_03_ai_unavailable(self):
        def unavailable(_): raise TimeoutError()
        r, m = diagnose(self.rows[0], self.schema, self.config, unavailable)
        self.assertEqual(m["mode"], "FALLBACK")
        self.assertIn("TimeoutError", m["reason"])
        self.assertTrue(validate_report(r, self.rows[0], self.schema))
    def test_04_malformed_model_output(self):
        r, m = diagnose(self.rows[0], self.schema, self.config, lambda _: {"bad": "format"})
        self.assertEqual(m["mode"], "FALLBACK")
    def test_05_no_model_metrics_override(self):
        r, m = diagnose(self.rows[0], self.schema, self.config, lambda _: {"likely_cause": "Load failed after 999 rows", "confidence": "HIGH"})
        self.assertEqual(m["mode"], "FALLBACK")
        self.assertEqual(r["summary"], self.rows[0]["summary"])
    def test_06_safe_model_hypothesis(self):
        r, m = diagnose(self.rows[0], self.schema, self.config, lambda _: {"likely_cause": "An interrupted load may explain the missing target keys.", "confidence": "HIGH"})
        self.assertEqual(m["mode"], "AI")
        self.assertEqual(r["confidence"], "MEDIUM")
        self.assertEqual(r["evidence_refs"], self.rows[0]["evidence_refs"])
        self.assertEqual(r["recommended_actions"], diagnose(self.rows[0], self.schema, self.config)[0]["recommended_actions"])
    def test_07_unsafe_model_output(self):
        r, m = diagnose(self.rows[0], self.schema, self.config, lambda _: {"likely_cause": "Execute SQL and delete source rows.", "confidence": "HIGH"})
        self.assertEqual(m["mode"], "FALLBACK")
    def test_08_schema_drift_blocked(self):
        x = next(r for r in self.rows if r["incident_id"] == "INC-04")
        r, m = diagnose(x, self.schema, self.config)
        self.assertFalse(m["allowlisted"])
        self.assertTrue(r["recommended_actions"][0].startswith("BLOCKED"))
        self.assertTrue(m["requires_human_approval"])
    def test_09_reject_changed_evidence(self):
        source = self.rows[0]
        r, _ = diagnose(source, self.schema, self.config)
        r["evidence_refs"] = ["invented.csv"]
        with self.assertRaises(ValueError):
            validate_report(r, source, self.schema)
    def test_10_reject_extra_model_field(self):
        source = self.rows[0]
        r, _ = diagnose(source, self.schema, self.config)
        r["metrics"] = {"fake": 123}
        with self.assertRaises(ValueError):
            validate_report(r, source, self.schema)
    def test_11_reject_duplicate_input(self):
        with self.assertRaises(ValueError):
            require_all_incidents(self.rows[:-1] + [self.rows[0]])
    def test_12_missing_evidence(self):
        source = copy.deepcopy(self.rows[0])
        source["evidence_refs"] = []
        with self.assertRaises(ValueError):
            diagnose(source, self.schema, self.config)

if __name__ == "__main__":
    unittest.main()
