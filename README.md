# AI-Powered Autonomous Data Pipeline Recovery & Reliability Platform

**NorthStar Retail Analytics**

An AI-assisted data pipeline reliability platform that detects pipeline incidents, analyses supporting evidence, assesses business impact, recommends safe recovery actions, and verifies recovery results through an interactive operational dashboard.

---

## 1. Project Overview

Modern retail businesses depend on reliable data pipelines to process orders, payments, inventory, and delivery information. Pipeline failures, duplicate records, incomplete data loads, schema changes, and delayed records can affect business reporting and decision-making.

The **AI-Powered Autonomous Data Pipeline Recovery & Reliability Platform** is designed to address these challenges through a centralized incident monitoring and recovery console.

The application processes synthetic pipeline metadata, task information, logs, data-quality results, and business datasets. It identifies potential incidents using deterministic Python-based checks, provides recovery recommendations, supports human-approved recovery simulations, and verifies the resulting data.

The platform uses AI-assisted explanations where available, while deterministic Python logic remains responsible for numerical calculations, incident validation, and recovery verification.

### Key Objectives

- Monitor pipeline execution and identify failures.
- Detect six predefined data pipeline incident scenarios.
- Calculate business impact using deterministic checks.
- Provide evidence-based incident explanations.
- Recommend safe and controlled recovery actions.
- Require human approval before simulated recovery execution.
- Preserve original source data.
- Verify recovery results using before-and-after comparisons.
- Maintain an audit history of recovery activities.

---

## 2. Key Features

### 2.1 Pipeline Observability

Collects and analyses pipeline execution information, including:

- Pipeline run status.
- Run identifiers and pipeline names.
- Execution duration.
- Source, processed, rejected, and loaded record counts.
- Task-level execution details.
- Pipeline logs and error messages.
- Data-quality validation results.

### 2.2 Deterministic Incident Detection

Identifies six predefined pipeline incident scenarios using evidence-based checks.

The system analyses record counts, duplicate keys, payment references, schema information, event dates, and data-quality failures.

### 2.3 AI Root-Cause Assistant

Provides an optional AI-assisted explanation of detected incidents.

The explanation can include:

- Incident summary.
- Likely root cause.
- Supporting evidence.
- Confidence label.
- Recommended diagnostic checks.

**Important:** AI-generated explanations are advisory. Deterministic Python checks are used for numerical calculations and verification. The dashboard must remain operational when an AI service is unavailable.

### 2.4 Business Impact Assessment

Evaluates the potential operational impact of pipeline incidents, including:

- Missing order records.
- Duplicate order records.
- Payment reconciliation differences.
- Invalid records.
- Affected inventory information.
- Delayed or missed records.
- Business dashboard metrics at risk.

### 2.5 Recovery Planner

Provides structured recovery recommendations for detected incidents.

Each recovery plan includes:

- Recovery action.
- Purpose.
- Preconditions.
- Expected outcome.
- Risk assessment.
- Rollback or containment strategy.
- Human approval requirement.

### 2.6 Human Approval Workflow

Provides an approval-controlled recovery process.

Users can review proposed actions and approve or reject them before simulated execution.

### 2.7 Recovery Simulation

Executes controlled recovery operations on separate staging data.

Implemented simulations cover:

- INC-01: Partial pipeline load.
- INC-02: Duplicate batch after retry.
- INC-05: Late-arriving data.
- INC-06: Data-quality threshold breach.

The original source datasets are preserved.

### 2.8 Post-Recovery Verification

Evaluates recovery results by comparing before-and-after metrics.

The verification module classifies incident outcomes as:

- `RESOLVED`
- `PARTIALLY_RESOLVED`
- `STILL_OPEN`

### 2.9 Audit History

Maintains recovery-related activity information and supports tracking of approval and simulation activities.

### 2.10 Interactive Dashboard

The Streamlit application provides the following sections:

| Dashboard Section | Purpose |
|---|---|
| Overview | Display overall pipeline health and incident metrics |
| Incidents | Review detected incidents and supporting evidence |
| Recovery Planner | Examine recommended recovery actions |
| Approval Center | Approve or reject proposed recovery actions |
| Simulator | Execute approved recovery simulations |
| Verification | Compare recovery results |
| Audit History | Review recorded recovery activities |

---

## 3. System Architecture

The platform follows a modular architecture consisting of the following layers.

```text
                  INPUT DATA LAYER
              CSV Files / JSON Files
                       |
                       v
              PIPELINE OBSERVABILITY
             Runs / Tasks / Logs / Metrics
                       |
                       v
             DETERMINISTIC INCIDENT
                  DETECTION
                       |
                       v
              AI ROOT-CAUSE ASSISTANT
              Evidence-Based Explanation
                       |
                       v
             BUSINESS IMPACT ASSESSMENT
                       |
                       v
                 RECOVERY PLANNER
                       |
                       v
             HUMAN APPROVAL WORKFLOW
                       |
                       v
              RECOVERY SIMULATION
                 Staging Data
                       |
                       v
             POST-RECOVERY VERIFICATION
                       |
                       v
              STREAMLIT DASHBOARD
                & AUDIT HISTORY
```

### Architecture Components

| Component | Responsibility |
|---|---|
| Input Layer | Load CSV and JSON datasets |
| Observability Engine | Analyse pipeline runs, tasks, and logs |
| Incident Detection | Identify pipeline incidents using deterministic rules |
| AI Assistant | Explain incident evidence and likely causes |
| Impact Assessment | Calculate operational impact |
| Recovery Planner | Generate structured recovery recommendations |
| Approval Workflow | Control simulated recovery execution |
| Simulator | Execute approved staging-based recovery |
| Verification | Compare before-and-after results |
| Dashboard | Present incidents, metrics, and recovery status |
| Audit Layer | Maintain recovery activity history |

---

## 4. Incident Scenario Coverage

The application investigates the six incident scenarios defined in the hackathon requirements.

| Incident ID | Incident Type | Investigation |
|---|---|---|
| INC-01 | Partial Pipeline Load | Identifies incomplete loads and recommends safe replay |
| INC-02 | Duplicate Batch After Retry | Identifies duplicate order IDs and recommends idempotent processing |
| INC-03 | Payment Reconciliation Mismatch | Investigates missing, duplicate, and mismatched payment references |
| INC-04 | Schema Drift | Investigates changes in source column names and data types |
| INC-05 | Late-Arriving Data | Identifies records earlier than the last successful watermark |
| INC-06 | Data-Quality Threshold Breach | Investigates invalid dates, missing references, and negative quantities |

**Recovery simulation coverage:** Automated staging-based simulations are implemented for INC-01, INC-02, INC-05, and INC-06. INC-03 and INC-04 have recovery recommendations and investigation support but do not have automated simulations in the current implementation.

---

## 5. Dataset Information

The application uses synthetic retail and pipeline datasets.

### Input Datasets

| File | Description |
|---|---|
| `pipeline_runs.csv` | Pipeline execution metadata |
| `pipeline_tasks.csv` | Individual pipeline task information |
| `pipeline_logs.csv` | Pipeline logs and error details |
| `orders_batch.csv` | Retail order records |
| `payments_batch.csv` | Payment transaction records |
| `inventory_snapshot.csv` | Inventory information |
| `data_quality_results.csv` | Data-quality validation results |
| `pipeline_config.json` | Pipeline configuration and thresholds |

### Baseline Dataset Validation

The restored dataset package was successfully validated with the following baseline records:

| Dataset | Records |
|---|---:|
| Orders | 500 |
| Payments | 500 |
| Inventory | 80 |
| Pipeline Runs | 6 |

All six incident scenario fixtures were also confirmed to be present with their expected row counts.

---

## 6. Technology Stack

| Technology | Purpose |
|---|---|
| Python | Core application and processing logic |
| Pandas | Data processing and analysis |
| Streamlit | Interactive dashboard |
| Plotly | Data visualization |
| JSON | Configuration and structured results |
| CSV | Dataset storage and processing |
| Pytest | Automated testing |
| GitHub | Source code management and collaboration |

---

## 7. Project Structure

The project is organized into separate modules for incident analysis, recovery planning, simulation, verification, dashboard functionality, and testing.

```text
NorthStar-Data-Pipeline-Reliability/
│
├── app.py
├── approval_workflow.py
├── demo_run.py
├── incident_adapter.py
├── recovery_planner.py
├── recovery_simulator.py
├── verification.py
├── validate_dataset_pack.py
│
├── config/
│
├── contracts/
│
├── data/
│   ├── raw/
│   └── scenarios/
│
├── reports/
│
├── tests/
│
├── .github/
│
├── requirements_member4.txt
└── README.md
```

*The directory listing above represents the main project organization. Individual files and generated outputs may vary depending on the current repository version.*

---

## 8. Installation and Setup

### Prerequisites

Install the following before running the application:

- Python 3.10 or later.
- pip package manager.
- Git.
- Visual Studio Code or another Python IDE.

### Step 1: Clone the Repository

```bash
git clone <YOUR_GITHUB_REPOSITORY_URL>
```

### Step 2: Navigate to the Project

```bash
cd <PROJECT_DIRECTORY>
```

### Step 3: Create a Virtual Environment

```bash
python -m venv venv
```

Activate it on Windows PowerShell:

```powershell
.\venv\Scripts\Activate.ps1
```

### Step 4: Install Dependencies

```bash
pip install -r requirements_member4.txt
```

### Step 5: Validate the Dataset Package

```bash
python validate_dataset_pack.py
```

Expected validation result:

```text
DATASET VALIDATION PASSED

- Baseline: 500 orders, 500 payments,
  80 inventory rows, 6 pipeline runs

- Scenario fixtures: INC-01 through INC-06
  present with expected row counts

- Configuration, schema contracts and
  shared interface contracts present
```

### Step 6: Launch the Dashboard

```bash
streamlit run app.py
```

Open the application in your browser:

```text
http://localhost:8501
```

---

## 9. Running Automated Tests

Execute the automated test suite using:

```bash
python -m pytest tests/test_member4.py -v
```

### Verified Test Coverage

The current automated test suite includes:

- Recovery plans matching their expected contracts.
- Recovery metrics validation.
- Repeatable recovery simulations.
- Preservation of original raw data.
- Prevention of pending, rejected, and reused recovery actions.
- Incident status verification.
- Dashboard execution without an AI service.

### Latest Verified Test Result

```text
9 passed in 8.55s
```

<em>All nine tests passed during the recorded project validation on 26 December 2026.</em>

---

## 10. Recovery Workflow

The platform follows a controlled recovery lifecycle.

1. Load pipeline metadata, logs, and business datasets.
2. Analyse pipeline execution and data-quality information.
3. Identify potential incidents using deterministic checks.
4. Review incident evidence and business impact.
5. Generate recovery recommendations.
6. Submit proposed recovery actions for human approval.
7. Execute approved simulations on staging data.
8. Rerun validation checks.
9. Compare before-and-after metrics.
10. Record and review recovery activity through the dashboard.

### Recovery Safety

The platform is designed with the following safety principles:

- Original source datasets remain unchanged.
- Recovery outputs are stored separately.
- Recovery simulations operate on local demonstration data.
- State-changing simulated actions require explicit approval.
- AI explanations do not directly execute recovery operations.
- Verification is performed after simulated recovery.

---

## 11. Results and Validation Summary

The following implementation results were verified during development:

| Validation Item | Result |
|---|---|
| Dataset package validation | PASSED |
| Baseline datasets | Validated |
| Six incident fixtures | Present |
| Recovery planning | Implemented for six incidents |
| Recovery simulations | Implemented for four incidents |
| Automated test cases | 9 passed |
| Dashboard launch | Successful |
| Raw source data preservation | Covered by automated tests |
| AI-independent dashboard execution | Passed automated test |

These results describe the current prototype implementation. They do not imply that all eight hackathon acceptance tests have been independently demonstrated.

---

## 12. Known Limitations and Future Enhancements

### Current Limitations

- The application uses synthetic datasets and local demonstration files.
- Automated recovery simulations currently cover four incident scenarios.
- INC-03 and INC-04 have investigation and recovery-planning support but require further simulation development.
- AI diagnosis is optional; deterministic fallback analysis is available.
- The current implementation is a prototype and is not connected to production systems.
- The current automated test suite contains nine tests; the complete hackathon acceptance checklist requires additional end-to-end demonstrations.

### Future Enhancements

- Implement automated recovery simulations for INC-03 and INC-04.
- Add a processed-batch registry for stronger idempotent processing.
- Extend dependency-aware pipeline recovery.
- Improve watermark and incremental backfill management.
- Add structured AI output validation.
- Expand incident prioritisation and recovery effectiveness scoring.
- Improve audit reporting and recovery history visualization.
- Add further automated acceptance tests.
- Support additional synthetic pipeline scenarios.

---

## 13. Safety and Security

This platform is designed for local demonstration and educational purposes.

- No production database connections are required.
- No real company data is required.
- No API keys or credentials should be committed to the repository.
- Source data should remain read-only during recovery simulations.
- Human approval is required for simulated state-changing actions.
- AI-generated recommendations must be reviewed before execution.

---

## 14. Contributors

This project was developed collaboratively as part of the Model Hackathon – Day 06.

**Recovery and UI Engineering Contribution**

Responsibilities included:

- Recovery planner implementation.
- Approval workflow development.
- Staging-based recovery simulations.
- Post-recovery verification.
- Streamlit dashboard development.
- Audit history and supporting documentation.
- Dataset and automated test validation.

---

## 15. Project Objective

The ultimate goal of the AI-Powered Autonomous Data Pipeline Recovery & Reliability Platform is to provide a centralized operational environment where data pipeline incidents can be identified, investigated, prioritized, and recovered through safe, approval-controlled workflows.

By combining deterministic data validation, AI-assisted diagnosis, controlled recovery simulation, and post-recovery verification, the platform demonstrates an approach to improving data pipeline reliability and operational transparency.

---

**Project:** AI-Powered Autonomous Data Pipeline Recovery & Reliability Platform

**Organization:** NorthStar Retail Analytics (Hackathon Scenario)

**Event:** Model Hackathon – Day 06

**Date:** 26 December 2026

**Status:** Prototype implemented and validated.
