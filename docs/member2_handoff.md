# Day 06 — Member 2 Handoff: Reliability & Incident Detection

**Contributor:** Siddiq
**Role:** Member 2 – Reliability & Incident Detection Engineer
**Branch:** `day06/siddiq` (built on Member 1 commit `d1b7692` from `origin/main`)
**Runtime:** Python 3.10+ (verified on Python 3.12.10), standard library only — zero external packages, zero AI API keys required.

## 1. Run Commands (from repository root)

```bash
python validate_dataset_pack.py
python run_member1.py
python run_member2.py detect
python run_member2.py show-proposals
python -m unittest discover -s tests/member2 -v
python -m unittest discover -s tests -v
python tests/member2/approved_staging_check.py --approve-temporary-tests "Siddiq - temporary tests only"
```

Optional single-incident detection:

```bash
python run_member2.py detect --incident INC-03
```

Record an explicit human review decision (authorization only — never executes recovery):

```bash
python run_member2.py review --incident INC-01 --decision APPROVE --approver "Reviewer Name" --role "Reliability Lead" --reason "Verified target keys and approved isolated replay."
python run_member2.py review --incident INC-01 --decision REJECT --approver "Reviewer Name" --role "Reliability Lead" --reason "Target reconciliation evidence is incomplete."
```

## 2. Verified Member 1 Integration

Member 2 directly reuses Member 1's interfaces in `src/ingestion.py` and `src/staging.py`:

- `src.ingestion.load_config`: reads `config/pipeline_config.json` paths, `expected_thresholds` (including `max_payment_amount_variance`), `watermark_field`, and `allowed_recovery_operations`.
- `src.ingestion.read_csv` and `src.ingestion.read_json`: UTF-8-BOM-safe ingestion with strict header/ragged-row validation.
- `src.ingestion.valid_value(value, "date")`: strict `YYYY-MM-DD` date validation for INC-06.
- `src.ingestion.inspect_schema`: drives INC-04 schema drift detection against `config/schema_contract.json` and `source_schema.json`.
- `src.ingestion.verify_shared_checksums`: verifies all 33 immutable shared input entries in `SHA256SUMS.txt` before and after `detect` and inside `approved_staging_check.py`.
- `src.staging.BatchStore`: exercised only in `tests/member2/approved_staging_check.py` inside a disposable `TemporaryDirectory()` (deleted before exit).

No raw data (`data/raw/`, `data/scenarios/`), configuration, contract, or Member 1 files were modified. Runtime logic never reads `tests/oracles/`.

## 3. Verified Incident Results (All 6 Rules)

| Incident | Run ID | Severity | Key Measured Findings | Business Impact |
|---|---|---|---|---|
| **INC-01** Partial Load | `RUN-INC-01` | **CRITICAL** | 500 source, 320 loaded, 180 missing (`fixture_matches_detected_missing_set: true`) | 68,222.09 net order value at risk; 68 products |
| **INC-02** Duplicate Batch | `RUN-INC-02` | **CRITICAL** | 1,000 input rows, 500 unique `order_id`, 500 excess duplicates (50.0%, batch `BATCH-20261226-02`) | 185,171.38 duplicate exposure; 79 products |
| **INC-03** Payment Reconciliation | `RUN-INC-03` | **HIGH** | 500 paid orders, 510 payment rows, 480 `SUCCESS` rows, 470 unique `SUCCESS` refs, 30 missing `SUCCESS` refs, 10 excess duplicate `SUCCESS` rows, 5 amount mismatches (each +2.50, subtotal +12.50). Expected: **185171.38**, Successful (incl. duplicates): **177117.55**, Net variance: **-8053.83** | 45 affected orders (9.0%); 35 products |
| **INC-04** Schema Drift | `RUN-INC-04` | **CRITICAL** | Missing `order_date`, added `order_timestamp`, `quantity` `integer` -> `string`, 500 affected rows; `compatible: false` | 500 blocked orders; 79 products |
| **INC-05** Late Arrivals | `RUN-INC-05` | **CRITICAL** | 20 of 20 records with `order_date` < watermark (`2026-12-25T23:59:59Z`) and `arrival_timestamp` > cutoff (`2026-12-26T00:00:00Z`) | 5,961.97 late order net value; 18 products |
| **INC-06** Data Quality Breach | `RUN-INC-06` | **HIGH** | 500 input rows, 10 invalid dates, 8 missing `customer_id`, 7 missing `product_id`, 5 negative quantities, **30** distinct invalid rows, **470** valid rows | 6.0% invalid; 6,813.47 reference value; 20 products |

All monetary calculations use Python `Decimal` with `ROUND_HALF_UP` to 2 decimal places (`0.01`).

## 4. Safety, Allowlist & Human Approval Gate

- Every live proposal in `reports/member2/recovery_proposals.json` starts as `approval_status = "PENDING"` and `execution_status = "NOT_EXECUTED"`.
- Human decisions require `APPROVE` or `REJECT`, `approver`, `approver_role`, and `reason`; duplicate decisions on non-pending proposals are rejected.
- Every proposal carries a SHA-256 `input_fingerprint` over the canonical incident report JSON. Changing evidence invalidates prior approval (`prior_review_invalidated` is recorded and status resets to `PENDING`).
- Recovery operations are checked against `config/pipeline_config.json` `allowed_recovery_operations`:
  - `INC-01` (`replay_batch_to_temporary_target`) — **ALLOWED**
  - `INC-02` (`deduplicate_staging_by_order_id`) — **ALLOWED**
  - `INC-03` (`reconcile_payment_references`) — **ALLOWED**
  - `INC-04` (`apply_approved_schema_mapping_in_staging`) — **BLOCKED_NOT_ALLOWLISTED** (stays blocked even if reviewed/approved until config authorizes it)
  - `INC-05` (`backfill_late_records_to_staging`) — **ALLOWED**
  - `INC-06` (`quarantine_invalid_rows`) — **ALLOWED**
- Live review audit trail (`reports/member2/human_approval_audit.csv`) and `reports/member2/*.live.json` are excluded from Git in `.gitignore`.

## 5. Downstream Team Integration

### Member 3 — AI Engineer
- **Consume:** `reports/member2/incident_results.json`, `reports/member2/incidents/INC-01.json` through `INC-06.json`, and `reports/member2/incident_metrics.json`.
- **Contract:** Emit explanations matching `contracts/incident_report.schema.json`. Reference `evidence_refs` verbatim. Never override counts, monetary totals, variances, or severity values.
- **Availability:** Teammate branch (`origin/day06/charan` / `origin/day06/premchand` / `origin/day06/channabasava`) was still at `da93531` (`Initial commit`) at integration time; AI modules are not yet available to test against.

### Member 4 — Recovery & UI Engineer
- **Consume:** `reports/member2/incident_summary.csv`, `reports/member2/recovery_proposals.json`, and `reports/member2/recovery_actions.json` (conforms strictly to `contracts/recovery_action.schema.json`).
- **Mandatory Guard:** Call `require_approved_proposal()` immediately before any state-changing local recovery simulation:

```python
from pathlib import Path
from member2_reliability.human_review import require_approved_proposal

proposal = require_approved_proposal(
    Path("reports/member2/recovery_proposals.json"),
    "INC-01",
    config_path=Path("config/pipeline_config.json"),
    expected_fingerprint=current_report_sha256,  # optional but recommended
)
```

- `require_approved_proposal()` raises `ReviewError` if the proposal is missing, not `APPROVED`, missing reviewer/role/timestamp/reason, has an invalid or mismatched `input_fingerprint`, has an unexpected `execution_status`, or is not in `allowed_recovery_operations` (blocking `INC-04`).
- Write simulated outputs only under `data/recovery/` or a temporary directory; never modify `data/raw/`.

### Member 5 — Testing & Audit Engineer
- **Consume:** `reports/member2/test_results.txt`, `reports/member2/temporary_test_results.json`, `reports/member2/incident_results.json`, and `reports/member2/incident_metrics.json`.
- **Verification baseline:**
  - `python validate_dataset_pack.py` — PASSED
  - `python -m unittest discover -s tests/member2 -v` — **25 passed**
  - `python -m unittest discover -s tests -v` — **37 passed** (12 Member 1 + 25 Member 2)
  - `python tests/member2/approved_staging_check.py --approve-temporary-tests "Siddiq - temporary tests only"` — PASSED (temporary SQLite staging deleted, live proposals still 6/6 `PENDING`, 33/33 shared input hashes unchanged)
- **Audit columns** when a human review runs (`reports/member2/human_approval_audit.csv`): `proposal_id`, `incident_id`, `run_id`, `batch_id`, `action_type`, `allowlisted`, `input_fingerprint`, `decision`, `approver`, `approver_role`, `reviewed_at`, `reason`, `metrics_before_json`, `metrics_after_json`, `execution_status`.

## 6. Generated Deliverables

- `reports/member2/incident_results.json`
- `reports/member2/incident_metrics.json`
- `reports/member2/incident_summary.csv`
- `reports/member2/incidents/INC-01.json` – `INC-06.json`
- `reports/member2/recovery_proposals.json` (all 6 `PENDING`)
- `reports/member2/recovery_actions.json` (all 6 `PROPOSED`, schema-valid)
- `reports/member2/test_results.txt`
- `reports/member2/temporary_test_results.json`

## 7. Known Limitations & Remaining Dependencies

- Synthetic local dataset only; no production databases, APIs, or distributed schedulers.
- No customer or product master tables exist in the dataset pack, so INC-06 detects blank `customer_id`/`product_id` keys rather than full referential integrity against master records.
- `INC-04` (`apply_approved_schema_mapping_in_staging`) remains blocked because `config/pipeline_config.json` does not authorize it in `allowed_recovery_operations`.
- The local CSV audit trail is suitable for a hackathon prototype, not a tamper-evident enterprise audit store.
- Member 3 (AI diagnosis), Member 4 (UI/recovery simulations), and Member 5 (full team-wide scorecard) branches were still at `Initial commit` (`da93531`) when this handoff was produced, so cross-branch integration tests against those modules could not yet be run.
- Source code baseline note: This branch integrates Siddiq's existing `Day06_Member2_Git_Patch.zip` package (`member2_reliability/`, `run_member2.py`, `tests/member2/`), upgraded to consume Member 1's `src/ingestion.py` interfaces, enforce `allowed_recovery_operations`, and include `tests/member2/approved_staging_check.py`.
