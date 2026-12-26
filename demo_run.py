"""Scripted TEST run (not a real human approval). Writes to reports/sample_run/ only."""
import os, json
from pathlib import Path
os.environ["RECOVERY_DIR"] = str(Path(__file__).parent / "reports" / "sample_run")
import pandas as pd, approval_workflow as aw, recovery_simulator as sim
from incident_adapter import load_incidents, recovery_dir
from recovery_planner import plan

card = []
for inc in ("INC-01", "INC-02", "INC-05", "INC-06"):
    a = aw.request(inc, f"{inc}-A2", sim.BATCH[inc]); aw.decide(a, "SCRIPTED TEST", True)
    r = sim.execute(a)
    card.append({"incident": inc, "status": r["recovery_status"], "before": r["before_metrics"], "after": r["after_metrics"]})
    print(inc, r["recovery_status"], r["before_metrics"], "->", r["after_metrics"])
a = aw.request("INC-02", "INC-02-A2", sim.BATCH["INC-02"]); aw.decide(a, "SCRIPTED TEST", False)
pd.DataFrame(card).to_csv(recovery_dir() / "effectiveness_scorecard.csv", index=False)
(recovery_dir() / "recovery_actions.json").write_text(json.dumps([x for i in load_incidents()[0] for x in plan(i["incident_id"])], indent=2))
