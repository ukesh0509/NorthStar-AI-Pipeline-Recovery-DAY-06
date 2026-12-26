"""Launch Member 2 from the shared project root.

Examples:
  python run_member2.py
  python run_member2.py detect --incident INC-03
  python run_member2.py review --incident INC-01 --decision REJECT --approver "Siddiq" --role "Reliability Engineer" --reason "Need to verify the target before replay"
  python run_member2.py show-proposals
"""
from member2_reliability.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
