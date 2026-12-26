"""Member 1: input validation, run view and approved staging demonstrations."""
import argparse, csv, json, tempfile, sys
from pathlib import Path
from datetime import datetime, timezone
from src.ingestion import ROOT, load_inputs, read_csv, read_json, inspect_schema, verify_shared_checksums
from src.staging import BatchStore

def write_csv(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

def ts(s):
    return datetime.fromisoformat(s.replace("Z","+00:00"))

def run_view(inputs):
    result=[]
    for r in inputs["pipeline_runs"]:
        tasks=[t for t in inputs["pipeline_tasks"] if t["run_id"]==r["run_id"]]
        result.append({**r, "duration_seconds":int((ts(r["end_time"])-ts(r["start_time"])).total_seconds()),
                       "failure_stage":";".join(t["task_name"] for t in tasks if t["task_status"]=="FAILED"),
                       "skipped_stages":";".join(t["task_name"] for t in tasks if t["task_status"]=="SKIPPED"),
                       "task_count":len(tasks), "log_count":sum(x["run_id"]==r["run_id"] for x in inputs["pipeline_logs"]),
                       "quality_failed_checks":sum(x["run_id"]==r["run_id"] and x["status"]=="FAIL" for x in inputs["data_quality"]),
                       "source_minus_rejected_minus_loaded":int(r["source_count"])-int(r["rejected_count"])-int(r["loaded_count"])})
    return result

def inspect_inputs(root):
    checksums=verify_shared_checksums(root)
    inputs=load_inputs(root)
    contract=inputs["schema_contract"]["tables"]
    schemas=[inspect_schema(root/"data/raw"/f,c) for f,c in contract.items()]
    if not all(x["compatible"] and x["duplicate_key_rows"]==0 for x in schemas):
        raise ValueError("Baseline schema/key invalid")
    s=root/"data/scenarios"
    drift=inspect_schema(s/"INC-04_Schema_Drift/source_schema_drift.csv",contract["orders_batch.csv"],
                         read_json(s/"INC-04_Schema_Drift/source_schema.json"))
    if drift["compatible"]: raise ValueError("Expected drift not detected")
    return inputs, {"shared_input_files_verified":len(checksums), "baseline_schemas":schemas,
                    "drift":drift,"drift_decision":"STOP_OR_QUARANTINE; mapping requires approval"}

def late_candidates(root):
    folder=root/"data/scenarios/INC-05_Late_Arrivals"
    _, rows=read_csv(folder/"late_arrivals.csv")
    watermark=ts(read_json(folder/"watermark.json")["last_successful_watermark"])
    candidates=[r for r in rows if ts(r["order_date"]+"T00:00:00Z") < watermark and ts(r["arrival_timestamp"]) > watermark]
    return candidates, watermark.isoformat()

def demos(root, sandbox, approver):
    if not approver.strip(): raise PermissionError("Human approval required")
    s=root/"data/scenarios"
    _, source=read_csv(s/"INC-01_Partial_Load/source_orders.csv")
    _, partial=read_csv(s/"INC-01_Partial_Load/loaded_partial.csv")
    _, remaining=read_csv(s/"INC-01_Partial_Load/not_yet_loaded.csv")
    source_map={r["order_id"]:r for r in source}
    if len(source_map)!=len(source) or len({r["order_id"] for r in partial})!=len(partial):
        raise ValueError("Partial source keys invalid")
    if any(source_map.get(r["order_id"])!=r for r in partial):
        raise ValueError("Partial target does not match source")
    missing=[r for r in source if r["order_id"] not in {x["order_id"] for x in partial}]
    if {r["order_id"]:r for r in missing}!={r["order_id"]:r for r in remaining}: raise ValueError("Partial fixture mismatch")
    target=BatchStore(sandbox/"partial.sqlite", sandbox=sandbox, approved_by=approver)
    initial=target.load("partial-fixture",partial)
    try: target.load("replay-missing",missing,fail_after=5)
    except RuntimeError: pass
    else: raise AssertionError("Controlled failure did not occur")
    rollback_count=target.count()
    assert rollback_count==len(partial)
    recovered=target.load("replay-missing",missing)
    replay=target.load("replay-missing",missing)
    assert recovered["after_rows"]==len(source) and replay["inserted_rows"]==0
    folder=s/"INC-02_Duplicate_Batch"
    _, retried=read_csv(folder/"retried_batch.csv")
    batch=read_json(folder/"batch_metadata.json")["batch_id"]
    dup=BatchStore(sandbox/"retry.sqlite",sandbox=sandbox,approved_by=approver)
    first=dup.load(batch,retried)
    second=dup.load(batch,retried)
    assert first["after_rows"]==len(source) and second["inserted_rows"]==0
    late, watermark=late_candidates(root)
    late_store=BatchStore(sandbox/"late.sqlite",sandbox=sandbox,approved_by=approver)
    late_first=late_store.load("late-backfill",late)
    late_second=late_store.load("late-backfill",late)
    assert late_second["inserted_rows"]==0
    return {"approval":approver,"sandbox":str(sandbox),"partial_load":{"source_rows":len(source),
            "initial":initial,"missing_rows":len(missing),"rollback_rows":rollback_count,"recovered":recovered,"rerun":replay},
            "duplicate_batch":{"first":first,"rerun":second},"late_arrivals":{"watermark":watermark,
            "candidate_rows":len(late),"backfill":late_first,"rerun":late_second,
            "published":False,"watermark_advanced":False}}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--approve-demo", metavar="APPROVER", help="Explicit approval for local isolated writes only")
    args=parser.parse_args()
    inputs, report=inspect_inputs(ROOT)
    late, watermark=late_candidates(ROOT)
    report["late_arrival_candidates"]=len(late)
    report["watermark"]=watermark
    print("SHARED INPUT HASHES PASS:",report["shared_input_files_verified"])
    for k,v in inputs.items():
        if isinstance(v,list): print(f"{k}: {len(v)} rows")
    print("BASELINE SCHEMA PASS:",len(report["baseline_schemas"]),"tables")
    print("SCHEMA DRIFT:",report["drift"])
    print("LATE ARRIVALS:",len(late))
    out=ROOT/"reports/member1"
    out.mkdir(parents=True,exist_ok=True)
    write_csv(out/"consolidated_run_view.csv",run_view(inputs))
    (out/"input_validation.json").write_text(json.dumps(report,indent=2)+"\n",encoding="utf-8")
    if args.approve_demo:
        # Always use a fresh, isolated directory to avoid mutating previous evidence.
        parent=ROOT/"data/recovery/member1"
        parent.mkdir(parents=True,exist_ok=True)
        sandbox=Path(tempfile.mkdtemp(prefix="approved_",dir=parent))
        evidence=demos(ROOT,sandbox,args.approve_demo)
        (out/"staging_demo_results.json").write_text(json.dumps(evidence,indent=2)+"\n",encoding="utf-8")
        print("PARTIAL LOAD PASS: initial",evidence["partial_load"]["initial"]["after_rows"],
              "rollback",evidence["partial_load"]["rollback_rows"],"recovered",evidence["partial_load"]["recovered"]["after_rows"])
        print("A1 RETRY PASS:",evidence["duplicate_batch"]["first"]["duplicate_input_rows"],
              "duplicate input rows; replay inserted",evidence["duplicate_batch"]["rerun"]["inserted_rows"])
        print("LATE BACKFILL PASS:",evidence["late_arrivals"]["backfill"]["inserted_rows"],"staged; no publication")
        print("APPROVED LOCAL DEMO COMPLETE")
    else:
        print("Read-only inspection complete. No recovery action executed.")
    verify_shared_checksums(ROOT)
    print("RAW AND SHARED INPUTS UNCHANGED")
if __name__=="__main__": main()
