import json
import pandas as pd, plotly.express as px, streamlit as st
import approval_workflow as aw, recovery_simulator as sim
from incident_adapter import load_incidents, recovery_dir, csv, ROOT
from recovery_planner import plan, SIMULATED

st.set_page_config(page_title="NorthStar Reliability Console", layout="wide")
st.title("NorthStar Data Pipeline Reliability Console")
incidents, source = load_incidents()
st.caption(f"Incident source: {source}. AI is not required by this console.")
ai_file = ROOT / "reports" / "ai_reports.json"
ai = {r["incident_id"]: r for r in json.loads(ai_file.read_text())} if ai_file.exists() else {}
runs = csv(ROOT / "data" / "raw" / "pipeline_runs.csv")
results = {p.name[:6]: json.loads(p.read_text()) for p in recovery_dir().glob("*_verification.json")}
hist = aw.history()
current = hist.drop_duplicates("approval_id", keep="last")
df = pd.DataFrame(incidents).merge(runs[["run_id", "pipeline_name"]], on="run_id", how="left")
df["status"] = [results.get(i, {}).get("recovery_status", s) for i, s in zip(df.incident_id, df.status)]
df["severity"] = df.severity.str.upper()

tabs = st.tabs(["Overview", "Incidents", "Recovery Planner", "Approval Center", "Simulator", "Verification", "Audit History"])
with tabs[0]:
    resolved = sum(r["recovery_status"] == "RESOLVED" for r in results.values())
    kpis = {"Pipeline runs": len(runs), "Incidents": len(df),
            **{s.title(): int((df.severity == s).sum()) for s in ["CRITICAL", "HIGH", "MEDIUM", "LOW"]},
            "Resolved": resolved, "Pending approvals": int((current.status == "PENDING").sum()),
            "Recovery success": f"{resolved / len(results):.0%}" if results else "No runs yet"}
    for i, (k, v) in enumerate(kpis.items()):
        if i % 3 == 0:
            cols = st.columns(3)
        cols[i % 3].metric(k, v)
    st.plotly_chart(px.bar(df, x="incident_id", y="affected_records", color="severity",
        color_discrete_map={"CRITICAL": "#b91c1c", "HIGH": "#ea580c", "MEDIUM": "#ca8a04", "LOW": "#16a34a"}))

pick = st.sidebar.selectbox("Selected incident", df.incident_id)
row = df[df.incident_id == pick].iloc[0]
actions = plan(pick)
with tabs[1]:
    st.dataframe(df[["incident_id", "run_id", "pipeline_name", "title", "severity", "status", "affected_stage",
                     "affected_records", "business_impact", "likely_cause"]], hide_index=True)
    st.subheader(f"{pick}: {row.title}")
    st.write("**Likely cause (hypothesis):**", ai.get(pick, {}).get("likely_cause", row.likely_cause))
    st.write("**Recommended action:**", actions[-1]["purpose"])
    with st.expander("Evidence", expanded=True):
        st.write(row.evidence_refs)
        st.json(row.metrics)
        logs = csv(ROOT / "data" / "raw" / "pipeline_logs.csv")
        st.dataframe(logs[logs.run_id == row.run_id], hide_index=True)
with tabs[2]:
    for a in actions:
        with st.expander(f"{a['action_id']}: {a['purpose']}", expanded=True):
            st.json(a)
with tabs[3]:
    if f"{pick}-A2" in SIMULATED:
        if st.button("Request approval", key="req"):
            aw.request(pick, f"{pick}-A2", sim.BATCH[pick])
            st.rerun()
    else:
        st.info("No automated simulation: this incident needs manual investigation.")
    name = st.text_input("Approver name or role")
    pending = current[current.status == "PENDING"]
    if pending.empty:
        st.write("No pending requests.")
    for r in pending.itertuples():
        st.warning(f"PENDING {r.approval_id}: {r.action_id} on {r.input_batch}")
        yes, no = st.columns(2)
        for col, label, ok in ((yes, "Approve", True), (no, "Reject", False)):
            if col.button(label, key=label + r.approval_id):
                if not name.strip():
                    st.error("Enter the approver name first.")
                else:
                    aw.decide(r.approval_id, name, ok)
                    st.rerun()
with tabs[4]:
    ready = current[current.status == "APPROVED"]
    if ready.empty:
        st.info("Nothing approved and waiting to run.")
    for r in ready.itertuples():
        if st.button(f"Run {r.action_id} ({r.approval_id})", key="run" + r.approval_id):
            sim.execute(r.approval_id)
            st.rerun()
with tabs[5]:
    if not results:
        st.info("No recoveries executed yet.")
    for inc, r in sorted(results.items()):
        st.subheader(f"{inc}: {r['recovery_status']}")
        t = pd.DataFrame({"before": r["before_metrics"], "after": r["after_metrics"]}).fillna(0)
        st.plotly_chart(px.bar(t, barmode="group"), key=inc)
        st.write("Passed:", r["checks_passed"], "Failed:", r["checks_failed"])
with tabs[6]:
    st.dataframe(hist, hide_index=True)
    st.download_button("Download audit log", hist.to_csv(index=False), "audit_log.csv")
