# Day 06 — Member 2 Architecture Diagram

**Contributor:** Siddiq — Member 2 (Reliability & Incident Detection Engineer)
**Branch:** `day06/siddiq` (built on Member 1 `d1b7692`)
**Runtime:** Python 3.10+ standard library only (zero AI runtime dependency)

## Visual Architecture Diagram

![Member 2 Architecture Diagram](member2_architecture.png)

## End-to-End Flow (Mermaid)

```mermaid
flowchart LR
    subgraph M1["1. Inputs & Member 1 (Read-Only)"]
        RAW["data/raw/ (7 CSVs)\ndata/scenarios/ (INC-01..06)\nSHA256SUMS.txt (33 entries)"]
        CFG["config/pipeline_config.json\nconfig/schema_contract.json\ncontracts/*.schema.json"]
        ING["src/ingestion.py\nload_config, read_csv, read_json,\nvalid_value, inspect_schema,\nverify_shared_checksums"]
        STG["src/staging.py\nBatchStore (SQLite)\n(disposable tests only)"]
        RAW --> ING
        CFG --> ING
    end

    subgraph M2["2. Member 2 — member2_reliability/ (run_member2.py)"]
        CLI["cli.py\ndetect | show-proposals | review"]
        DET["detector.py\nINC-01..INC-06 rules\nDecimal math & severity policy"]
        PRO["proposals.py\nPENDING proposals, SHA-256 fingerprint,\nallowlist check, atomic JSON write"]
        REV["human_review.py\nrecord_human_decision()\nrequire_approved_proposal()"]
        CLI --> DET --> PRO --> REV
    end

    subgraph OUT["3. Generated Outputs (reports/member2/)"]
        EV["incident_results.json\nincident_metrics.json\nincident_summary.csv\nincidents/INC-01..06.json"]
        PROP["recovery_proposals.json (6/6 PENDING)\nrecovery_actions.json (schema-valid)"]
        AUD["human_approval_audit.csv (.gitignored)\ntest_results.txt\ntemporary_test_results.json"]
    end

    subgraph GATE["4. Human Approval & Safety Gate"]
        HR["Human Reviewer\nAPPROVE | REJECT + role + reason"]
        GUARD{"require_approved_proposal()\n1. APPROVED?\n2. reviewer/role/time/reason?\n3. SHA-256 fp match?\n4. allowlisted? (INC-04 BLOCKED)"}
        HR --> GUARD
    end

    subgraph TEAM["5. Downstream Team Consumers"]
        M3["Member 3 — AI Engineer\nExplains evidence only\n(cannot alter metrics)"]
        M4["Member 4 — Recovery / UI\nLocal sims in data/recovery/ only\nafter gate passes"]
        M5["Member 5 — Testing / Audit\nOracle checks & scorecard"]
    end

    ING --> DET
    CFG -. "allowed_recovery_operations" .-> PRO
    DET --> EV
    PRO --> PROP
    REV --> AUD
    PROP --> HR
    GUARD -->|"PASS (INC-01,02,03,05,06)"| M4
    GUARD -. "BLOCKED (INC-04)" .-> PROP
    EV --> M3
    EV --> M5
    AUD --> M5
    STG -. "temp dir only" .-> AUD
```

## Layer Responsibilities

| Layer | Owner | Files | Key Responsibility |
|---|---|---|---|
| **Input & Ingestion** | Member 1 | `data/raw/`, `data/scenarios/`, `config/`, `contracts/`, `src/ingestion.py` | Immutable synthetic data, config, schema contracts, CSV/JSON readers, schema inspection, SHA-256 checksum checks |
| **CLI & Checksums** | Member 2 | `run_member2.py`, `member2_reliability/cli.py` | Orchestrates `detect`, `show-proposals`, and `review`; verifies 33/33 shared input checksums before and after `detect` |
| **Deterministic Rules** | Member 2 | `member2_reliability/detector.py` | Executes all 6 incident rules (`INC-01`–`INC-06`), calculates exact `Decimal` reconciliation and business impact, assigns documented severities |
| **Proposal Engine** | Member 2 | `member2_reliability/proposals.py` | Generates 6 approval-gated `PENDING` proposals, computes SHA-256 `input_fingerprint`, checks `allowed_recovery_operations`, writes atomically |
| **Human Review Gate** | Member 2 | `member2_reliability/human_review.py` | Validates `APPROVE`/`REJECT` decisions, appends 15-column audit CSV, enforces fail-closed `require_approved_proposal()` guard |
| **Reports & Evidence** | Member 2 | `reports/member2/*`, `docs/screenshots/member2/*` | Machine-readable JSON/CSV handoff outputs, unit/staging test results, 6 real IDE screenshots |
| **Disposable Staging Verification** | Member 2 + Member 1 | `tests/member2/approved_staging_check.py`, `src/staging.py` | Temporary SQLite verification of replay, rollback, deduplication, isolated late backfill, and `INC-04` blocking; temp directory deleted on exit |

## Key Safety Boundaries

1. **Read-only source data:** `data/raw/`, `data/scenarios/`, `config/`, `contracts/`, and `tests/oracles/` are never modified. All 33 entries in `SHA256SUMS.txt` pass before and after `detect` and staging checks.
2. **Zero AI runtime dependency:** Deterministic detection, impact calculation, severity assignment, and reconciliation run entirely in Python standard library using `Decimal`.
3. **No oracle leakage:** Runtime modules never read `tests/oracles/`; oracle JSONs are imported only in `tests/member2/test_detector.py`.
4. **Fail-closed allowlist & human gate:** Live proposals remain `PENDING` / `NOT_EXECUTED`. Recording approval never executes recovery. `INC-04` (`apply_approved_schema_mapping_in_staging`) is marked `BLOCKED_NOT_ALLOWLISTED` and rejected by `require_approved_proposal()` even if approved.
5. **Isolated runtime state:** `reports/member2/human_approval_audit.csv`, `reports/member2/*.live.json`, `/data/recovery/`, and `*.sqlite` are excluded from Git in `.gitignore`.
