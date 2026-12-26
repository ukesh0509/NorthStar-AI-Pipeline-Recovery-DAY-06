"""Command-line interface for Member 2's reliability engine and review gate."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from src.ingestion import verify_shared_checksums

from .detector import DataInputError, analyze_all, analyze_one, write_reports
from .human_review import ReviewError, record_human_decision
from .proposals import write_proposals

INCIDENTS = ["INC-01", "INC-02", "INC-03", "INC-04", "INC-05", "INC-06"]


def _add_root_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--data-root", type=Path, default=Path.cwd(),
        help="Shared dataset root containing data/, config/, and contracts/ (default: current folder).",
    )


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Member 2: deterministic incident detection and human-review proposal workflow."
    )
    subparsers = parser.add_subparsers(dest="command")

    detect = subparsers.add_parser("detect", help="Detect all six incidents and create reports/proposals.")
    _add_root_argument(detect)
    detect.add_argument("--incident", choices=INCIDENTS, help="Analyze one incident only.")
    detect.add_argument("--output-dir", type=Path, default=Path("reports/member2"))

    review = subparsers.add_parser("review", help="Record a human APPROVE/REJECT decision (never executes recovery).")
    _add_root_argument(review)
    review.add_argument("--incident", choices=INCIDENTS, required=True)
    review.add_argument("--decision", choices=["APPROVE", "REJECT"], required=True)
    review.add_argument("--approver", required=True, help="Human approver name or team identifier.")
    review.add_argument("--role", default="Human Reviewer", help="Approver's role (default: Human Reviewer).")
    review.add_argument("--reason", required=True, help="Reason for approval or rejection; required for audit.")
    review.add_argument("--output-dir", type=Path, default=Path("reports/member2"))

    show = subparsers.add_parser("show-proposals", help="Display current recovery proposals and their approval status.")
    _add_root_argument(show)
    show.add_argument("--output-dir", type=Path, default=Path("reports/member2"))

    return parser


def _resolve_output(root: Path, output_dir: Path) -> Path:
    return output_dir if output_dir.is_absolute() else root / output_dir


def _run_detect(args: argparse.Namespace) -> int:
    root = args.data_root.resolve()
    output_dir = _resolve_output(root, args.output_dir)
    verified_before = verify_shared_checksums(root) if (root / "SHA256SUMS.txt").is_file() else []
    reports = [analyze_one(root, args.incident)] if args.incident else analyze_all(root)
    write_reports(reports, output_dir)
    config_file = root / "config/pipeline_config.json"
    proposals = write_proposals(
        reports,
        output_dir / "recovery_proposals.json",
        output_dir / "recovery_actions.json",
        config_path=config_file if config_file.is_file() else None,
    )
    verified_after = verify_shared_checksums(root) if (root / "SHA256SUMS.txt").is_file() else []

    print("\nMEMBER 2 – DETERMINISTIC INCIDENT DETECTION")
    print("=" * 100)
    print(f"Data root : {root}")
    print(f"Reports   : {output_dir.resolve()}")
    if verified_before:
        print(f"Checksums : {len(verified_before)} shared input files verified before; {len(verified_after)} after (unchanged)")
    print("-" * 100)
    print(f"{'INCIDENT':<12} {'SEVERITY':<12} {'STATUS':<12} {'AFFECTED':<12} SUMMARY")
    print("-" * 100)
    for report in reports:
        basis = report["severity_basis"]
        print(
            f"{report['incident_id']:<12} {report['severity']:<12} {report['status']:<12} "
            f"{basis['affected_count']:<12} {report['summary']}"
        )
    print("-" * 100)
    print(f"Completed: {len(reports)} incident(s); {len(proposals)} approval-gated proposal(s) created/updated.")
    print("Raw input files were read only. No recovery action was executed.")
    print("Outputs: incident_results.json, incident_summary.csv, incident_metrics.json,")
    print("         incidents/*.json, recovery_proposals.json, recovery_actions.json")
    print("\nNext: python run_member2.py review --incident INC-01 --decision REJECT --approver 'Your Name' --role 'Reliability Lead' --reason 'Need target reconciliation first'")
    return 0


def _run_review(args: argparse.Namespace) -> int:
    root = args.data_root.resolve()
    output_dir = _resolve_output(root, args.output_dir)
    result = record_human_decision(
        output_dir / "recovery_proposals.json",
        output_dir / "human_approval_audit.csv",
        incident_id=args.incident,
        decision=args.decision,
        approver=args.approver,
        approver_role=args.role,
        reason=args.reason,
    )
    print(json.dumps(result, indent=2))
    print("\nImportant: this records authorization only. It does not execute recovery.")
    if result["approval_status"] == "APPROVED":
        print("Member 4 may now check the approval record and run its separately implemented, reversible simulator.")
    else:
        print("Member 4 must not execute the proposed recovery for this incident.")
    return 0


def _run_show(args: argparse.Namespace) -> int:
    root = args.data_root.resolve()
    path = _resolve_output(root, args.output_dir) / "recovery_proposals.json"
    if not path.exists():
        print("No proposal file found. Run: python run_member2.py detect")
        return 2
    proposals = json.loads(path.read_text(encoding="utf-8"))
    for proposal in proposals:
        allow_status = proposal.get("allowlist_status", "UNKNOWN")
        fp = (proposal.get("input_fingerprint") or "")[:12]
        print(
            f"{proposal['incident_id']} | {proposal['approval_status']} | {allow_status} | {proposal['action_type']} | fp={fp}\n"
            f"  Purpose: {proposal['purpose']}\n"
            f"  Preconditions: {'; '.join(proposal['preconditions'])}\n"
            f"  Risk: {proposal['risk']}\n"
            f"  Expected: {proposal['expected_outcome']}\n"
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    raw_args = list(sys.argv[1:] if argv is None else argv)
    known_commands = {"detect", "review", "show-proposals", "-h", "--help"}
    # Backward-compatible default: `python run_member2.py` means `detect`.
    if not raw_args or raw_args[0] not in known_commands:
        raw_args.insert(0, "detect")
    parser = build_parser()
    args = parser.parse_args(raw_args)
    try:
        if args.command == "detect":
            return _run_detect(args)
        if args.command == "review":
            return _run_review(args)
        if args.command == "show-proposals":
            return _run_show(args)
        parser.print_help()
        return 0
    except (DataInputError, ReviewError, ValueError, OSError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
