"""Member 2: deterministic reliability and incident detection engine."""

from .detector import analyze_all, analyze_one, write_reports
from .human_review import require_approved_proposal, record_human_decision
from .proposals import build_proposals, write_proposals

__version__ = "1.1.0"

__all__ = [
    "analyze_all",
    "analyze_one",
    "build_proposals",
    "record_human_decision",
    "require_approved_proposal",
    "write_proposals",
    "write_reports",
]
