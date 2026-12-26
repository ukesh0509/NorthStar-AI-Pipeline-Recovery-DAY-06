# Day 06 - Member 1: Pipeline & Data Engineer
Contributor: Nimmanapalli Ukesh Reddy

## Run from the repository root
Python 3.10+; standard library only. No database service, Spark, API key or AI service required.
```cmd
python validate_dataset_pack.py
python -m src.data_generator
python tests/test_member1.py
python run_member1.py
python run_member1.py --approve-demo "Nimmanapalli Ukesh Reddy"
```
The last invocation explicitly approves ONLY isolated local synthetic staging operations.
Default execution is read-only against source data, with reports written under reports/member1.
Every approved run uses a fresh recovery subdirectory under data/recovery/member1; delete the
specific demo subdirectory if you want to discard that run. Raw files remain unchanged.
Do not commit these local SQLite outputs or Python caches.

## Ownership and interface
- Shared pack files retain original bytes, paths, schema and incident IDs.
- `src/data_generator.py`: runs original seed-606 synthetic generator in a temporary directory,
  compares all 22 generated data files to the supplied pack; JSON newline differences on Windows
  are normalized only for generator comparison, not stored-file SHA validation.
- `src/ingestion.py`: read_json(path), read_csv(path) -> (columns, list[dict]),
  load_config(root), load_inputs(root) -> dict keyed by pipeline_config.json source_paths.
  CSV values stay as strings so detector can assess malformed and intentionally invalid records.
  inspect_schema(path, expected, declared=None) reports added/removed/type change and invalid values.
  Duplicate keys are separate metrics; business validation (including negative quantities) belongs to Member 2.
- `src/staging.py`: BatchStore for local SQLite staging; requires approval, unique order_id,
  canonical batch fingerprint, conflicting duplicate rejection and transactional rollback.
- `run_member1.py`: creates run-view, validates baseline and drift, detects late candidates.
  Optional explicitly approved demo seeds 320 rows, simulates rollback, stages missing 180,
  replays unchanged batch; deduplicates 1000 retry rows, then handles 20 late candidates separately.
  The late batch stays isolated; no watermark advance or publish.
- `config/`, `contracts/`, `data/raw/`, `data/scenarios/` and `tests/oracles/`:
  original shared files. Oracle files are test-only, not detector inputs.
- `tests/test_member1.py`: individual tests, not the final team-wide acceptance suite.

## Evidence outputs
- reports/member1/input_validation.json
- reports/member1/consolidated_run_view.csv
- reports/member1/staging_demo_results.json (only after explicit approval)
- reports/member1/test_results.txt (capture test stdout/stderr locally)
- Local SQLite approval history: approval_audit table (in each demo database).

The immutable input hash check validates the 33 data/config/contract/oracle entries in the original
SHA256SUMS.txt. The original shared README is copied to docs/shared_data_pack_readme.md so the
repository-level README is not overwritten. The original manifest lists README.md and generator
files too; the Member 1 input verification intentionally checks only immutable input entries.
The original dataset README describes eight required inputs: seven CSVs plus pipeline config JSON.

## Scope and limitations
Synthetic fixtures only. No production targets or AI operations. Actual staging/recovery publishing
and final dashboard approval workflow remain with Member 4; incident rules with Member 2 and full
acceptance results with Member 5. SQLite is a local transactional demonstration, not a production
distributed system; this implementation does not infer semantic string-vs-integer type changes
from CSV values alone (the drift fixture supplies declared source schema).
