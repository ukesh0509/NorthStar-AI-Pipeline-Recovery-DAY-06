"""Generate Member 3 advisory reports from Member 2's existing deterministic report."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import tempfile
from member3_ai.diagnosis import diagnose, require_all_incidents
from member3_ai.provider import configured_provider

ROOT = Path(__file__).resolve().parent

def load_json(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))

def input_path():
    published = ROOT / "reports/member2/incident_results.json"
    if published.is_file():
        return published
    return Path(tempfile.gettempdir()) / "northstar_member2_incidents.json"

def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

def run(source_path, mode="fallback"):
    raw = source_path.read_bytes()
    sources = require_all_incidents(json.loads(raw.decode("utf-8-sig")))
    schema = load_json(ROOT / "contracts/incident_report.schema.json")
    config = load_json(ROOT / "config/pipeline_config.json")
    results, modes = [], []
    for source in sorted(sources, key=lambda r: r["incident_id"]):
        report, status = diagnose(source, schema, config, configured_provider if mode == "ai" else None)
        results.append(report)
        modes.append(status)
        print(f"{source['incident_id']} | {source['severity']} | {status['mode']} | schema PASS | {source['summary']}")
    out = ROOT / "reports/member3"
    # Only write member-owned report files, never source data or upstream reports.
    if out.resolve().parent != (ROOT / "reports").resolve():
        raise ValueError("Unexpected output path")
    if source_path.read_bytes() != raw:
        raise RuntimeError("Input changed while running")
    write_json(out / "ai_incident_reports.json", results)
    # Member 4's current console reads this shared read-only report alias.
    write_json(ROOT / "reports/ai_reports.json", results)
    write_json(out / "diagnosis_manifest.json", {"input_sha256": hashlib.sha256(raw).hexdigest(),
        "input_incidents": len(sources), "requested_mode": mode, "reports_validated": len(results),
        "input_unchanged": True, "execution_status": "NOT_EXECUTED", "incidents": modes})
    for report in results:
        write_json(out / "incidents" / f"{report['incident_id']}.json", report)
    with (out / "diagnosis_summary.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["incident_id", "severity", "mode", "confidence", "allowlisted", "execution_status"])
        writer.writeheader()
        by_id = {r["incident_id"]: r for r in sources}
        for report, status in zip(results, modes):
            writer.writerow({"incident_id": report["incident_id"], "severity": by_id[report["incident_id"]]["severity"],
                "mode": status["mode"], "confidence": report["confidence"], "allowlisted": status["allowlisted"],
                "execution_status": status["execution_status"]})
    print(f"PASS: {len(results)}/6 reports; source unchanged; execution NOT_EXECUTED")
    print("Output: reports/member3/ai_incident_reports.json")
    return results, modes

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=input_path(), help="Member 2 incident_results.json")
    parser.add_argument("--mode", choices=("fallback", "ai"), default="fallback",
                        help="AI mode explicitly sends selected synthetic evidence to the configured endpoint")
    args = parser.parse_args()
    run(args.input, args.mode)

if __name__ == "__main__":
    main()
