# Day 06 — Member 2 Walkthrough, Contribution Report, Demo Script & Viva Guide

**Contributor:** Siddiq
**Role:** Member 2 – Reliability & Incident Detection Engineer
**Project:** AI-Powered Autonomous Data Pipeline Recovery & Reliability Platform (NorthStar Retail Analytics)

---

## 1. End-to-End Data Flow (Beginner Overview)

```mermaid
flowchart LR
    A["Shared Raw Data and Config<br/>(data/raw, data/scenarios, config/)"] --> B["Member 1: src/ingestion.py<br/>CSV/JSON reader, schema & checksum validator"]
    B --> C["Member 2: detector.py<br/>6 deterministic rules + Decimal math"]
    C --> D["incident_results.json<br/>incident_metrics.json<br/>incident_summary.csv<br/>incidents/INC-01..06.json"]
    C --> E["Member 2: proposals.py<br/>Safe proposals + SHA-256 fingerprint + allowlist check"]
    E --> F["recovery_proposals.json (all PENDING)<br/>recovery_actions.json (all PROPOSED)"]
    F --> G["Member 2: human_review.py<br/>APPROVE/REJECT + audit CSV + require_approved_proposal()"]
    D --> H["Member 3: AI Diagnosis<br/>(explains evidence, cannot alter metrics)"]
    G --> I["Member 4: Recovery Simulator & UI<br/>(runs local recovery only if approved & allowlisted)"]
    D --> J["Member 5: Tests & Audit<br/>(oracle comparisons & scorecard)"]
    G --> J
```

**Core principle:** Python computes every number, variance, and severity **deterministically** (with zero AI calls). AI explains evidence; humans approve actions; Member 4 executes isolated local recovery only after Member 2's gate passes.

---

## 2. File-by-File, Class-by-Class & Function-by-Function Guide

### A. `run_member2.py` (Project-Root Entry Point)
- Tiny launcher calling `member2_reliability.cli.main()`.
- Lets teammates run `python run_member2.py detect`, `python run_member2.py show-proposals`, or `python run_member2.py review ...` from the repo root.

### B. `member2_reliability/__init__.py`
- Exposes Member 2's public API: `analyze_all`, `analyze_one`, `write_reports`, `build_proposals`, `write_proposals`, `record_human_decision`, and `require_approved_proposal`.

### C. `member2_reliability/detector.py` (The 6 Deterministic Rules)
- **Class `DataInputError(RuntimeError)`:** Clean error raised when a required file, config key, JSON object, or numeric value is missing or malformed.
- **Helper functions:**
  - `_load_pipeline_config(data_root)` — calls Member 1's `src.ingestion.load_config(data_root)`.
  - `read_csv(path)` — calls Member 1's `src.ingestion.read_csv(path)` so headers and ragged rows are validated consistently.
  - `read_json(path)` — calls Member 1's `src.ingestion.read_json(path)` and verifies the root value is a JSON object (`dict`).
  - `decimal_value(value, *, default=None)` — converts values safely to Python `Decimal` (no binary float rounding bugs).
  - `money(value)` — rounds `Decimal` to 2 decimal places (`0.01`) using `ROUND_HALF_UP` and returns a string like `"185171.38"`.
  - `parse_datetime(value)` — parses ISO-8601 timestamps (turning trailing `Z` into `+00:00` and defaulting naive dates to UTC).
  - `is_valid_iso_date(value)` — delegates to Member 1's `src.ingestion.valid_value(value.strip(), "date")` for strict `YYYY-MM-DD` checking.
  - `order_net_amount(row)` — computes `(quantity * unit_price - discount)` quantized to `0.01` with `Decimal`.
  - `duplicate_groups(rows, key)` — groups rows by business key and returns keys appearing more than once.
  - `unique_products(rows)` — sorted distinct non-empty `product_id` values affected by an incident.
  - `_load_run_context(data_root, incident_id)` — reads `pipeline_runs.csv`, `pipeline_tasks.csv`, `pipeline_logs.csv`, and `data_quality_results.csv` via paths from `config/pipeline_config.json`, computes duration, gathers failed/warning/skipped tasks, and builds `evidence_refs`.
  - `_make_report(...)` — applies the documented severity policy and wraps every rule into the common report shape (`incident_id`, `run_id`, `rule_id`, `severity`, `status`, `summary`, `severity_basis`, `metrics`, `business_impact`, `run_context`, `evidence_refs`, `notes`).
- **Six detector functions (mapped in `DETECTORS`):**
  1. `detect_incident_01(data_root)` — **Partial Load:** compares `source_orders.csv` IDs minus `loaded_partial.csv` IDs; cross-checks `not_yet_loaded.csv`.
  2. `detect_incident_02(data_root)` — **Duplicate Batch:** groups `retried_batch.csv` by `order_id`; excess rows = sum of `(group_size - 1)`.
  3. `detect_incident_03(data_root)` — **Payment Reconciliation:** compares orders against `SUCCESS`-only payments using `Decimal` and `max_payment_amount_variance` from `config/pipeline_config.json`.
  4. `detect_incident_04(data_root)` — **Schema Drift:** calls Member 1's `src.ingestion.inspect_schema` on `source_schema_drift.csv` with `config/schema_contract.json` and `source_schema.json`.
  5. `detect_incident_05(data_root)` — **Late Arrivals:** flags rows where `event_time < last_successful_watermark` AND `arrival_time > arrival_cutoff` using `watermark_field` from `watermark.json` / config.
  6. `detect_incident_06(data_root)` — **Data Quality Breach:** checks invalid dates, blank `customer_id`, blank `product_id`, and negative `quantity`; counts union of unique invalid `order_id`s and checks breaches against thresholds.
- **Orchestration & output:**
  - `analyze_all(data_root)` — runs all six rules in order.
  - `analyze_one(data_root, incident_id)` — runs one selected rule.
  - `write_reports(reports, output_dir)` — writes `incident_results.json`, `incidents/INC-01.json`–`INC-06.json`, `incident_summary.csv`, and `incident_metrics.json`.

### D. `member2_reliability/proposals.py` (Safe Proposals & Fingerprinting)
- `PROPOSAL_TEMPLATES` — purpose, preconditions, risk, and rollback/containment templates for `INC-01`–`INC-06`.
- `_load_allowed_operations(config_path)` — reads `allowed_recovery_operations` from `config/pipeline_config.json`.
- `_expected_outcome(report)` — generates expected post-recovery counts directly from calculated metrics.
- `build_proposals(reports, *, config_path=None)` — creates 6 proposals starting `PENDING` / `NOT_EXECUTED`, adds `allowlisted` (`True`/`False`), `allowlist_status` (`ALLOWED` / `BLOCKED_NOT_ALLOWLISTED`), and computes a SHA-256 `input_fingerprint` over the canonical incident report JSON.
- `_atomic_write_json(path, value)` — writes to a temp file, flushes + `fsync`, then atomically swaps via `os.replace` so partial writes cannot corrupt proposal state.
- `_recovery_action_contract(proposals)` — projects proposals into the strict 9-field `contracts/recovery_action.schema.json` format.
- `write_proposals(reports, output_path, actions_path=None, *, config_path=None)` — preserves prior `APPROVED`/`REJECTED` decisions **only** if `input_fingerprint` is identical; if evidence changed, resets to `PENDING` and records `prior_review_invalidated`.

### E. `member2_reliability/human_review.py` (Approval Gate & Audit CSV)
- **Class `ReviewError(RuntimeError)`:** Raised whenever approval is missing, incomplete, rejected, duplicate, stale, or not allowlisted.
- `AUDIT_COLUMNS` — 15 audit fields including `allowlisted` and `input_fingerprint`.
- `_load_allowed_operations(config_path)` — fails closed if `config/pipeline_config.json` or `allowed_recovery_operations` is missing/invalid.
- `load_proposal(proposals_path, incident_id)` — loads one proposal from the JSON array.
- `require_approved_proposal(proposals_path, incident_id, *, config_path=None, expected_fingerprint=None)` — **Member 4's read-only guard.** Verifies: (1) `requires_human_approval is True`, (2) `approval_status == "APPROVED"`, (3) approver, role, timestamp, and reason all present, (4) valid 64-char SHA-256 `input_fingerprint` (matching `expected_fingerprint` if supplied), (5) `action_type` in `allowed_recovery_operations`, and (6) `execution_status` in `{"NOT_EXECUTED", "READY_FOR_MEMBER4"}`.
- `_sync_action_contract(proposals_path, proposals)` — keeps `recovery_actions.json` status synchronized (`PROPOSED` / `APPROVED` / `REJECTED`).
- `record_human_decision(...)` — validates decision/identity/role/reason, blocks duplicate reviews, appends an audit row to `human_approval_audit.csv`, writes updated proposals atomically, and keeps `execution_status = "NOT_EXECUTED"`.

### F. `member2_reliability/cli.py` (Command-Line Interface)
- Subcommands: `detect`, `review`, `show-proposals` (defaulting to `detect` if called with no subcommand).
- In `_run_detect`, runs Member 1's `verify_shared_checksums()` before and after detection when `SHA256SUMS.txt` exists.
- In `_run_show`, displays status, allowlist status (`ALLOWED` / `BLOCKED_NOT_ALLOWLISTED`), action type, and short SHA-256 fingerprint.

### G. Tests
- `tests/member2/test_detector.py` — 13 tests (all 6 incidents vs oracles, Member 1 ingestion integration, Decimal exactness, severities, watermark/cutoff fields, single-incident mode, idempotent reruns & checksums).
- `tests/member2/test_human_review.py` — 12 tests (pending by default, approval + audit without execution, rejection blocks, duplicate blocked, missing approver/reason rejected, changed evidence invalidates, unchanged evidence preserves, allowlist metadata, INC-04 blocked even if approved, stale fingerprint rejected, missing file/unknown incident blocked, JSON contract validation).
- `tests/member2/approved_staging_check.py` — disposable temporary SQLite test script reusing Member 1's `BatchStore` for INC-01 replay/rollback, INC-02 deduplication, INC-05 isolated late backfill, and INC-04 allowlist blocking; deletes temp directory before exit and writes `reports/member2/temporary_test_results.json`.

---

## 3. Formulas & Severity Policy

| Formula / Rule | Definition |
|---|---|
| Net order amount | `Decimal(quantity) * Decimal(unit_price) - Decimal(discount)` rounded to `0.01` (`ROUND_HALF_UP`) |
| Duplicate excess rows | `sum(len(group) - 1)` for groups with `len(group) > 1` on `order_id` |
| Missing payment refs | `expected_order_ids - successful_order_ids` (`PENDING` excluded) |
| Duplicate successful payments | `sum(len(rows) - 1)` per order having > 1 `SUCCESS` payment |
| Amount mismatch | `abs(first_success_amount - expected_order_amount) > max_payment_amount_variance` (`0.01`) |
| Net payment variance | `sum(all SUCCESS payment amounts incl. duplicates) - sum(expected order amounts)` = `177117.55 - 185171.38 = -8053.83` |
| Late arrival | `order_date < last_successful_watermark` AND `arrival_timestamp > arrival_cutoff` |
| Distinct invalid rows (INC-06) | `len(invalid_dates ∪ missing_customers ∪ missing_products ∪ negative_quantities)` |
| **CRITICAL** severity | Failed core pipeline stage, duplicate rate >= 10%, or late-arrival rate >= 50% |
| **HIGH** severity | Affected rate >= 2% (and not Critical) |
| **MEDIUM** severity | Affected count > 0 and rate < 2% |
| **LOW** severity | Affected count == 0 |

---

## 4. Individual Contribution Report (Siddiq — Member 2)

- **Role:** Reliability & Incident Detection Engineer (`day06/siddiq`).
- **Delivered:**
  - Deterministic reliability engine (`member2_reliability/` + `run_member2.py`) integrated directly with Member 1's `src/ingestion.py` and `config/pipeline_config.json`.
  - All 6 incident rules (`INC-01`–`INC-06`) verified independently against raw/scenario inputs with Python `Decimal` monetary arithmetic.
  - Approval-gated recovery proposal generator with SHA-256 evidence fingerprinting, atomic JSON writes, and `allowed_recovery_operations` enforcement (keeping `INC-04` schema mapping blocked).
  - Human review CLI + `require_approved_proposal()` integration gate for Member 4 + `human_approval_audit.csv` audit trail (excluded from Git via `.gitignore`).
  - 25 Member 2 unit tests (37 combined passing tests with Member 1's 12 tests) plus disposable SQLite staging verification script `tests/member2/approved_staging_check.py`.
  - Complete structured outputs under `reports/member2/` and handover/walkthrough documentation under `docs/`.
- **Safety confirmed:** Zero raw dataset modifications (33/33 `SHA256SUMS.txt` verified before & after), zero live approvals recorded (6/6 proposals remain `PENDING`), zero AI runtime dependencies, temporary SQLite staging deleted after verification.

---

## 5. Three-Minute Live Demonstration Script

- **0:00–0:30 — Role & Safety Framing:**
  "I'm Siddiq, Member 2 — Reliability & Incident Detection Engineer. My module sits between Member 1's ingestion and Members 3/4/5. It uses pure Python standard library and `Decimal` math — zero AI dependencies, raw files read-only, and nothing executes without human approval and config allowlisting."
- **0:30–1:15 — Run Detection:**
  Run `python run_member2.py detect`. Point out: 33 shared input checksums verified before and after, all 6 incidents detected (`INC-01` 180 missing CRITICAL, `INC-02` 500 duplicates CRITICAL, `INC-03` `-8053.83` variance HIGH, `INC-04` schema drift CRITICAL, `INC-05` 20 late arrivals CRITICAL, `INC-06` 30 invalid / 470 valid HIGH).
- **1:15–1:55 — Show Proposals & Safety Guard:**
  Run `python run_member2.py show-proposals`. Highlight: every proposal starts `PENDING`, carries a SHA-256 evidence fingerprint, and `INC-04` shows `BLOCKED_NOT_ALLOWLISTED` because Member 1's `pipeline_config.json` does not authorize schema mapping.
- **1:55–2:35 — Run Full Tests + Disposable Staging Check:**
  Run `python -m unittest discover -s tests -v` (37/37 OK) and `python tests/member2/approved_staging_check.py --approve-temporary-tests "Siddiq - temporary tests only"`. Show rollback at 320 rows, recovery to 500, idempotent replay inserting 0, 20 late arrivals isolated without advancing watermark, `INC-04` blocked even after approval, and temporary staging deleted.
- **2:35–3:00 — Team Handoff:**
  "Member 3 reads `incident_results.json` for AI explanation without changing numbers; Member 4 must call `require_approved_proposal()` before local simulations; Member 5 verifies against `tests/oracles/` using `test_results.txt` and `temporary_test_results.json`."

---

## 6. Fifteen Expected Viva Questions & Answers

1. **Why not use an LLM to calculate incident counts and revenue variance?**
   LLMs can hallucinate or round numbers unpredictably. Python rules with `Decimal` produce exact, reproducible, auditable figures; AI only explains the deterministic evidence.
2. **Why use Python `Decimal` instead of `float` for INC-03?**
   Binary floating point represents decimals like `0.1` approximately, causing cent-level drift. `Decimal` with `ROUND_HALF_UP` guarantees exact `177117.55 - 185171.38 = -8053.83`.
3. **Why are the 30 `PENDING` payments counted as missing in INC-03?**
   Per `contracts/team_integration_contract.md`, only `SUCCESS` payments satisfy an expected paid order reference; `PENDING` payments are not confirmed revenue.
4. **How are duplicate `SUCCESS` payments handled in INC-03 amount mismatch checks?**
   The first `SUCCESS` row per `order_id` is compared to the expected order net amount (yielding 5 mismatches, each +2.50 = +12.50), while the 10 extra `SUCCESS` rows are reported separately. Overall net variance (`-8053.83`) includes all `SUCCESS` rows.
5. **How do you prevent double-counting in INC-06 if one order has multiple defects?**
   We collect failing `order_id`s into four Python `set`s and take their union (`invalid_dates | missing_customers | missing_products | negative_quantities`), guaranteeing distinct order counts.
6. **What does Member 2 actually reuse from Member 1?**
   `load_config`, `read_csv`, `read_json`, `valid_value`, `inspect_schema`, and `verify_shared_checksums` from `src/ingestion.py`, plus `BatchStore` from `src/staging.py` in disposable staging tests.
7. **Does runtime detection read `tests/oracles/`?**
   No. Oracle JSON files are used solely inside `tests/member2/test_detector.py` for verification assertions.
8. **What happens if source data changes after a human approves a proposal?**
   The SHA-256 `input_fingerprint` changes. Re-running detection resets the proposal to `PENDING` and logs `prior_review_invalidated`, and `require_approved_proposal(..., expected_fingerprint=...)` blocks execution.
9. **Why is `INC-04` still blocked even if a reviewer approves it?**
   `apply_approved_schema_mapping_in_staging` is not in `config/pipeline_config.json`'s `allowed_recovery_operations`, and `require_approved_proposal()` fails closed when an operation is not allowlisted.
10. **Does recording `APPROVE` execute recovery?**
    No. `record_human_decision()` only records authorization in JSON + CSV audit; `execution_status` remains `NOT_EXECUTED`. Member 4 runs local recovery only after passing `require_approved_proposal()`.
11. **Why are live audit CSVs excluded in `.gitignore`?**
    Operational review decisions and local audit trails are runtime state, not source code; committing them would pollute the repo with fake or stale approvals.
12. **How do you ensure atomic updates to `recovery_proposals.json`?**
    Write to a temporary file in the same directory, flush + `os.fsync()`, and swap cleanly with `os.replace()` so a crash never leaves half-written JSON.
13. **Why did `tests/member2/__init__.py` matter?**
    Without `__init__.py`, `python -m unittest discover -s tests -v` skipped the `tests/member2/` subfolder and only ran Member 1's 12 tests; adding it enables all 37 combined tests in one command.
14. **How does INC-05 prove late arrivals without modifying the watermark?**
    It checks `event_time < last_successful_watermark` AND `arrival_time > arrival_cutoff`, flags 20 candidates, and in disposable staging isolates them in a separate SQLite DB with `published: false` and `watermark_advanced: false`.
15. **What are the biggest limitations you should disclose?**
    Synthetic local data only; no customer/product master tables to verify non-blank foreign keys; local CSV audit trail isn't tamper-evident enterprise logging; `INC-04` remains blocked by config allowlist; and Members 3/4/5 branches were still at `Initial commit` during this run.
