import sys, unittest, tempfile
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from src.ingestion import ROOT, load_inputs, inspect_schema, read_csv, read_json, verify_shared_checksums
from src.staging import BatchStore
from src.data_generator import verify_reproducibility
from run_member1 import inspect_inputs, late_candidates, demos, run_view

def rows(rel): return read_csv(ROOT/rel)[1]

class Member1Tests(unittest.TestCase):
    def test_shared_asset_hashes(self):
        self.assertGreater(len(verify_shared_checksums()), 25)
    def test_generator_reproduces_shared_data(self):
        self.assertEqual(verify_reproducibility(),22)
    def test_baseline_counts(self):
        x=load_inputs()
        self.assertEqual([len(x[k]) for k in ("orders","payments","inventory","pipeline_runs","pipeline_tasks","pipeline_logs","data_quality")],[500,500,80,6,22,6,11])
    def test_schema_drift(self):
        _,r=inspect_inputs(ROOT)
        d=r["drift"]
        self.assertEqual(d["missing_fields"],["order_date"])
        self.assertEqual(d["added_fields"],["order_timestamp"])
        self.assertEqual(d["type_changed_fields"],{"quantity":{"expected":"integer","actual":"string"}})
        self.assertFalse(d["compatible"])
    def test_quality_invalid_values(self):
        c=load_inputs()["schema_contract"]["tables"]["orders_batch.csv"]
        r=inspect_schema(ROOT/"data/scenarios/INC-06_Quality_Breach/orders_with_quality_breach.csv",c)
        self.assertEqual(r["invalid_values"],{"customer_id":8,"product_id":7,"order_date":10})
        # Negative quantities are syntactically integers; business validation belongs to Member 2.
    def test_run_summary(self):
        r=run_view(load_inputs())
        self.assertEqual(len(r),6)
        self.assertEqual(r[0]["source_minus_rejected_minus_loaded"],180)
        self.assertEqual(r[0]["failure_stage"],"load")
        self.assertEqual(r[3]["skipped_stages"],"transform;load")
    def test_late_arrivals(self):
        self.assertEqual(len(late_candidates(ROOT)[0]),20)
    def test_demo_scenarios(self):
        with tempfile.TemporaryDirectory() as tmp:
            d=demos(ROOT,Path(tmp),"Unit test approver")
            self.assertEqual(d["partial_load"]["rollback_rows"],320)
            self.assertEqual(d["partial_load"]["recovered"]["after_rows"],500)
            self.assertEqual(d["duplicate_batch"]["first"]["duplicate_input_rows"],500)
            self.assertEqual(d["duplicate_batch"]["rerun"]["inserted_rows"],0)
            self.assertEqual(d["late_arrivals"]["backfill"]["inserted_rows"],20)
            self.assertFalse(d["late_arrivals"]["published"])
    def test_no_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(PermissionError): BatchStore(Path(tmp)/"x.db",sandbox=tmp,approved_by="")
            self.assertEqual(list(Path(tmp).iterdir()),[])
    def test_cross_batch_conflicts_and_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            t=BatchStore(Path(tmp)/"x.db",sandbox=tmp,approved_by="Test")
            a={"order_id":"A","quantity":"1"}
            b={"order_id":"B","quantity":"1"}
            t.load("one",[a])
            self.assertEqual(t.load("two",[a,b])["inserted_rows"],1)
            with self.assertRaises(ValueError): t.load("one",[b])
            with self.assertRaises(ValueError): t.load("three",[{"order_id":"0","quantity":"1"},dict(a,quantity="2")])
            self.assertEqual(t.count(),2)
    def test_conflicting_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            t=BatchStore(Path(tmp)/"x.db",sandbox=tmp,approved_by="Test")
            with self.assertRaises(ValueError): t.load("one",[{"order_id":"A","quantity":"1"},{"order_id":"A","quantity":"2"}])
            self.assertEqual(t.count(),0)
    def test_outside_sandbox_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(ValueError): BatchStore(Path(tmp).parent/"outside.db",sandbox=tmp,approved_by="Test")

if __name__=="__main__": unittest.main(verbosity=2)
