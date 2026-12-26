# Day 06 — Member 2 Testing Report

**Contributor:** Siddiq — Member 2 (Reliability & Incident Detection Engineer)
**Repository:** `https://github.com/ukesh0509/NorthStar-AI-Pipeline-Recovery-DAY-06`
**Branch:** `day06/siddiq` (built on Member 1 `d1b7692`)
**Environment:** Windows PowerShell 5.1, Python `3.12.10`, Python standard library only (zero external packages, zero AI API keys)
**Primary Machine-Readable Evidence:** [test_results.txt](../reports/member2/test_results.txt) | [temporary_test_results.json](../reports/member2/temporary_test_results.json) | [incident_summary.csv](../reports/member2/incident_summary.csv)

---

## 1. Executive Summary

| Verification Suite | Command | Result | Key Evidence |
|---|---|---|---|
| **Dataset Pack Validator** | `python validate_dataset_pack.py` | **PASS** | 500 orders, 500 payments, 80 inventory rows, 6 runs, INC-01–INC-06 |
| **Member 1 Read-Only Check** | `python run_member1.py` | **PASS** | 33/33 SHA-256 hashes verified, 3 baseline schemas valid, INC-04 drift, 20 late arrivals |
| **Python Bytecode Compile** | `python -m compileall -q member2_reliability run_member2.py tests/member2` | **PASS** | Exit code 0, zero syntax errors |
| **Member 2 Incident Detection** | `python run_member2.py detect` | **PASS** | 6/6 incidents detected, 33/33 checksums unchanged before & after |
| **Proposal Inspection** | `python run_member2.py show-proposals` | **PASS** | 6/6 `PENDING`, `INC-04` marked `BLOCKED_NOT_ALLOWLISTED`, SHA-256 fingerprints shown |
| **Member 2 Unit Suite** | `python -m unittest discover -s tests/member2 -v` | **25 / 25 PASS** | 3.818s (recorded in `test_results.txt`), exit code 0 |
| **Combined Team Suite (M1 + M2)** | `python -m unittest discover -s tests -v` | **37 / 37 PASS** | 12 Member 1 + 25 Member 2 (1.581s in real screenshot run), exit code 0 |
| **Disposable SQLite Staging Check** | `python tests/member2/approved_staging_check.py --approve-temporary-tests "Siddiq - temporary tests only"` | **PASS** | Rollback, replay, dedup, late backfill, `INC-04` block, temp dir deleted, live state untouched |
| **Raw & Live-State Integrity** | SHA-256 & file existence check | **PASS** | 33/33 shared files unchanged; 6/6 live proposals `PENDING`; no live `human_approval_audit.csv` |

---

## 2. Incident Oracle Reconciliation Matrix (`INC-01` – `INC-06`)

All six incidents are computed deterministically from raw/scenario files (`tests/oracles/` is never read by runtime code). Monetary values use Python `Decimal` (`ROUND_HALF_UP` to `0.01`).

| Incident | Run ID | Rule ID | Severity | Affected / Scope | Key Measured Values vs Expected Oracle | Status |
|---|---|---|---|---|---|---|
| **INC-01** Partial Load | `RUN-INC-01` | `RULE-INC01-PARTIAL-LOAD` | `CRITICAL` | 180 / 500 (36.0%) | Source `500`, loaded `320`, missing `180` (`fixture_matches_detected_missing_set: true`); net value at risk `68222.09` | **PASS** |
| **INC-02** Duplicate Batch | `RUN-INC-02` | `RULE-INC02-DUPLICATE-ORDER-KEY` | `CRITICAL` | 500 / 1000 (50.0%) | Input `1000`, unique `order_id` `500`, excess duplicates `500`, batch `BATCH-20261226-02`; exposure `185171.38` | **PASS** |
| **INC-03** Payment Recon | `RUN-INC-03` | `RULE-INC03-PAYMENT-RECONCILIATION` | `HIGH` | 45 / 500 (9.0%) | Paid orders `500`, total payments `510`, `SUCCESS` rows `480`, unique `SUCCESS` refs `470`, missing `30` (`PENDING` excluded), duplicate `SUCCESS` rows `10`, mismatches `5` (`+12.50` subtotal), expected `185171.38`, successful `177117.55`, **net variance `-8053.83`** | **PASS** |
| **INC-04** Schema Drift | `RUN-INC-04` | `RULE-INC04-SCHEMA-CONTRACT-DRIFT` | `CRITICAL` | 500 / 500 (100.0%) | Missing `order_date`, added `order_timestamp`, `quantity` `integer` → `string`, `member1_schema_check.compatible: false`, `duplicate_key_rows: 0` | **PASS** |
| **INC-05** Late Arrivals | `RUN-INC-05` | `RULE-INC05-LATE-ARRIVAL-WATERMARK` | `CRITICAL` | 20 / 20 (100.0%) | `event_dates_before_watermark: 20` (`< 2026-12-25T23:59:59Z`), `arrival_after_cutoff: 20` (`> 2026-12-26T00:00:00Z`), net value `5961.97` | **PASS** |
| **INC-06** Quality Breach | `RUN-INC-06` | `RULE-INC06-DATA-QUALITY-THRESHOLD` | `HIGH` | 30 / 500 (6.0%) | Invalid dates `10`, missing `customer_id` `8`, missing `product_id` `7`, negative quantity `5`, distinct invalid `30`, valid `470` | **PASS** |

---

## 3. Unit Test Breakdown (37 / 37 Passed)

### A. Member 2 Detector Tests (`tests/member2/test_detector.py` — 13 / 13 PASS)

1. `test_all_six_incidents_are_detected` — confirms all 6 IDs, `DETECTED` status, `RULE-` prefix, `evidence_refs`, severity, `metrics`, `business_impact`.
2. `test_all_six_severities_and_policy_basis` — asserts exact severities (`INC-01/02/04/05` `CRITICAL`, `INC-03/06` `HIGH`) and non-empty `severity_basis`.
3. `test_idempotent_repeated_detection_and_checksums` — verifies two consecutive runs emit byte-identical `incident_results.json`, `incident_metrics.json`, and `incident_summary.csv`, with unchanged 33/33 checksums.
4. `test_inc01_partial_load` — matches oracle (`500`, `320`, `180`, exact missing key set).
5. `test_inc02_duplicate_retry` — matches oracle (`1000`, `500`, `500`, key `["order_id"]`).
6. `test_inc03_decimal_exactness_and_variance_breakdown` — independently recomputes `Decimal` totals (`185171.38`, `177117.55`, `-8053.83`, `+12.50`, 5 mismatched IDs).
7. `test_inc03_payment_reconciliation` — matches all INC-03 oracle counts and variance.
8. `test_inc04_schema_drift` — matches oracle (`order_date` missing, `order_timestamp` added, `quantity` `integer` → `string`, rename flag).
9. `test_inc05_late_arrivals` — matches oracle (`20` late, `20` before watermark, `20` after watermark).
10. `test_inc05_watermark_and_cutoff_fields` — asserts exact watermark and cutoff timestamps.
11. `test_inc06_quality_breach` — matches oracle (`500`, `30`, `470`, `10`, `8`, `7`, `5`).
12. `test_member1_ingestion_integration` — confirms Member 2 matches Member 1 `inspect_schema()` and `load_config()` paths in `evidence_refs`.
13. `test_single_incident_mode` — verifies `analyze_one(DATA_ROOT, "INC-03")`.

### B. Member 2 Human Review & Safety Gate Tests (`tests/member2/test_human_review.py` — 12 / 12 PASS)

1. `test_all_proposals_start_pending_and_require_approval` — 6 `PENDING` proposals, 6 `PROPOSED` actions, gate blocks `INC-01`.
2. `test_allowlist_metadata_matches_pipeline_config` — `INC-01/02/03/05/06` `ALLOWED`; `INC-04` `BLOCKED_NOT_ALLOWLISTED`.
3. `test_approval_records_audit_but_does_not_execute` — audit CSV row written with `metrics_before_json`, `execution_status == "NOT_EXECUTED"`, action synced to `APPROVED`.
4. `test_changed_evidence_invalidates_previous_approval` — mutating `loaded_rows` resets status to `PENDING`, adds `prior_review_invalidated`, and blocks gate.
5. `test_detection_does_not_reset_existing_approval` — unchanged evidence fingerprint preserves prior decision.
6. `test_inc04_blocked_by_config_allowlist_even_if_approved` — approving `INC-04` still raises `ReviewError` ("not authorized by allowed_recovery_operations").
7. `test_missing_proposal_file_and_unknown_incident_blocked` — both raise `ReviewError`.
8. `test_missing_reason_or_approver_is_rejected` — blank reason or approver rejected before writing audit.
9. `test_recovery_actions_conform_to_json_contract` — validates every entry against `contracts/recovery_action.schema.json` (required keys, no extra properties, regex, enum).
10. `test_rejection_blocks_recovery` — `REJECT` decision blocks gate and syncs action contract to `REJECTED`.
11. `test_second_decision_is_rejected` — duplicate review on an already-reviewed proposal fails closed.
12. `test_stale_evidence_fingerprint_rejected_by_gate` — passing mismatched `expected_fingerprint` raises `ReviewError`.

### C. Member 1 Regression Tests (`tests/test_member1.py` — 12 / 12 PASS)

`test_baseline_counts`, `test_conflicting_duplicates`, `test_cross_batch_conflicts_and_rollback`, `test_demo_scenarios`, `test_generator_reproduces_shared_data`, `test_late_arrivals`, `test_no_approval`, `test_outside_sandbox_blocked`, `test_quality_invalid_values`, `test_run_summary`, `test_schema_drift`, `test_shared_asset_hashes`.

---

## 4. Disposable Local SQLite Staging Check Results

Executed at `2026-12-26T08:40:52+00:00` with explicit flag `--approve-temporary-tests "Siddiq - temporary tests only"` (reusing Member 1's `src.staging.BatchStore` strictly inside a `tempfile.TemporaryDirectory()`):

| Scenario | Operation | Verified Outcome |
|---|---|---|
| **INC-01** Partial Load | `replay_batch_to_temporary_target` | Seeded `320` → controlled failure triggered rollback (remained `320`) → recovered missing `180` (`500` total) → idempotent replay inserted `0` |
| **INC-02** Duplicate Batch | `deduplicate_staging_by_order_id` | Batch `BATCH-20261226-02`: `1000` input → `500` unique (`500` duplicate input rows dropped) → idempotent replay inserted `0` |
| **INC-05** Late Arrivals | `backfill_late_records_to_staging` | Watermark `2026-12-25T23:59:59+00:00`: `20` candidates staged → idempotent replay inserted `0`; `published: false`, `watermark_advanced: false` |
| **INC-04** Schema Mapping | `apply_approved_schema_mapping_in_staging` | `blocked_even_when_approved: true` (`not authorized by allowed_recovery_operations in config/pipeline_config.json`) |
| **Cleanup & Integrity** | Post-run assertions | `temporary_staging_deleted: true`, `live_proposals_modified: false`, `live_audit_modified: false`, `shared_input_files_verified_before: 33`, `shared_input_files_verified_after: 33` |

---

## 5. Mandatory Acceptance Tests (Day 06 PDF) — Member 2 Coverage

| # | Acceptance Test | Member 2 Status | Notes |
|---|---|---|---|
| 1 | Replay one batch twice without duplicates | **PASS** | `INC-02` in disposable SQLite check (`+0` on replay) + Member 1 tests |
| 2 | Partial load safe restart / staging recovery | **PASS** | `INC-01` rollback at `320`, recovery to `500`, `+0` on replay |
| 3 | Schema change detected | **PASS** | `INC-04` detects missing `order_date`, added `order_timestamp`, `quantity` type change |
| 4 | Payment mismatch exact variance | **PASS** | `INC-03` exact `Decimal` net variance `-8053.83` (plus `+12.50` first-row mismatches) |
| 5 | Late-arriving records watermark/backfill | **PASS** | `INC-05` detects `20/20`, isolated backfill without advancing watermark |
| 6 | Post-recovery checks before/after (≥ 2 sims) | **PASS (staging)** | Verified in `temporary_test_results.json` for `INC-01`, `INC-02`, `INC-05` (published UI sims owned by Member 4) |
| 7 | AI unavailable → deterministic detection works | **PASS (engine)** | Zero AI imports or API calls anywhere in `member2_reliability/` (dashboard proof owned by Member 4) |
| 8 | Example of rejected / approval-required action | **PASS (unit + guard)** | All 6 live proposals `PENDING`; `REJECT` verified in `test_rejection_blocks_recovery`; `INC-04` blocked even if approved |

---

## 6. Screenshot Evidence Index

Captured directly from Antigravity IDE running on Windows PowerShell in this repository (`docs/screenshots/member2/`):

1. [01_dataset_validation_and_member1_inspection.png](screenshots/member2/01_dataset_validation_and_member1_inspection.png) — `validate_dataset_pack.py` & `run_member1.py`
2. [02_member2_incident_detection.png](screenshots/member2/02_member2_incident_detection.png) — `run_member2.py detect` (6 incidents, 33/33 checksums)
3. [03_recovery_proposals_and_allowlist.png](screenshots/member2/03_recovery_proposals_and_allowlist.png) — `run_member2.py show-proposals` (`INC-01`–`INC-05`, `INC-04` `BLOCKED_NOT_ALLOWLISTED`)
4. [04_proposals_tail_and_combined_tests_part1.png](screenshots/member2/04_proposals_tail_and_combined_tests_part1.png) — `INC-06` tail & combined `unittest` run (all 25 Member 2 tests `ok`)
5. [05_combined_tests_pass_and_staging_start.png](screenshots/member2/05_combined_tests_pass_and_staging_start.png) — `Ran 37 tests in 1.581s OK` & start of `approved_staging_check.py`
6. [06_temporary_staging_results_and_inc04_guard.png](screenshots/member2/06_temporary_staging_results_and_inc04_guard.png) — disposable SQLite results & `INC-04` allowlist guard

---

## 7. Safety Checks & Known Limitations

- **Safety verified:** Zero raw dataset modifications, zero secrets/API keys, zero AI imports (`openai`, `anthropic`, `google.genai`, `langchain`, `litellm`), zero runtime `tests/oracles/` references, no live `human_approval_audit.csv`, all 6 live proposals remain `PENDING` / `NOT_EXECUTED`.
- **Known limitations:**
  - Synthetic local data only; no production systems or delivery-event CSV are included in the Day 06 shared pack.
  - No customer/product master tables exist, so `INC-06` checks blank keys rather than master-table referential integrity.
  - `INC-04` schema mapping remains blocked until authorized in `config/pipeline_config.json`.
  - Cross-branch tests against Member 3 (AI), Member 4 (UI/recovery simulations), and Member 5 (full scorecard) are pending because those teammate branches were still at `da93531` (`Initial commit`).
  - Not yet added in Member 2 (optional enhancements noted during PDF review): A6 priority ranking score/order, multi-step automated-vs-human recovery plans (Mission E), `NEEDS_INVESTIGATION` fallback status, explicit `INC-06` `ACCEPT`/`QUARANTINE`/`STOP` field, full 30-ID lists alongside 20-ID samples in `INC-03`/`INC-06`, and a helper to populate `metrics_after_json` after Member 4 runs recovery.
