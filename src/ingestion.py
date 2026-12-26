"""Read-only CSV/JSON ingestion and schema inspection for the shared Day06 pack."""
import csv, json, re, hashlib
from pathlib import Path
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

ROOT = Path(__file__).resolve().parents[1]
def read_json(path):
    with Path(path).open(encoding="utf-8-sig") as f:
        return json.load(f)

def read_csv(path):
    with Path(path).open(newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames
        if not fields or len(set(fields)) != len(fields) or any(not x for x in fields):
            raise ValueError(f"Missing/duplicate CSV header: {path}")
        rows = list(reader)
        if any(None in r or any(v is None for v in r.values()) for r in rows):
            raise ValueError(f"Ragged CSV rows: {path}")
        return fields, rows

def load_config(root=ROOT):
    root = Path(root).resolve()
    cfg = read_json(root / "config/pipeline_config.json")
    if not {"source_paths", "expected_thresholds", "retry_limit", "allowed_recovery_operations", "safety"} <= cfg.keys():
        raise ValueError("Config missing required keys")
    if any(cfg["safety"].get(k) is not True for k in (
        "raw_files_read_only", "write_recovery_to_separate_location",
        "human_approval_required_for_state_changes", "ai_must_not_execute_sql_or_shell")):
        raise ValueError("Unsafe config")
    if type(cfg["retry_limit"]) is not int or cfg["retry_limit"] < 0:
        raise ValueError("Invalid retry limit")
    for rel in cfg["source_paths"].values():
        p = (root / rel).resolve()
        if not p.is_relative_to(root) or not p.is_file():
            raise ValueError(f"Missing or out-of-root source: {rel}")
    return cfg

def load_inputs(root=ROOT):
    root = Path(root).resolve()
    cfg = load_config(root)
    return {k: read_csv(root / v)[1] if v.endswith(".csv") else read_json(root / v)
            for k, v in cfg["source_paths"].items()}

def valid_value(value, typ):
    if value is None or not str(value).strip():
        return False
    try:
        if typ == "integer": return bool(re.fullmatch(r"[+-]?\d+", value))
        if typ == "date": return date.fromisoformat(value).isoformat() == value
        if typ == "timestamp": return datetime.fromisoformat(value.replace("Z", "+00:00")).tzinfo is not None
        if typ == "string": return isinstance(value, str)
        match = re.fullmatch(r"decimal\((\d+),(\d+)\)", typ)
        if match:
            n = Decimal(value)
            precision, scale = map(int, match.groups())
            return n.is_finite() and n == n.quantize(Decimal(1).scaleb(-scale)) and abs(n) < Decimal(10)**(precision-scale)
    except (ValueError, InvalidOperation, TypeError):
        return False
    raise ValueError(f"Unknown type: {typ}")

def inspect_schema(path, expected, declared=None, allowed_extra=()):
    fields, rows = read_csv(path)
    columns = expected["columns"]
    missing = sorted(set(columns) - set(fields))
    extra = sorted(set(fields) - set(columns) - set(allowed_extra))
    actual = (declared or {}).get("columns", {})
    if declared is not None and set(actual) != set(fields):
        raise ValueError("Declared source schema differs from CSV header")
    changed = {k: {"expected": columns[k], "actual": actual[k]}
               for k in columns.keys() & actual.keys() if columns[k] != actual[k]}
    invalid = {k: sum(not valid_value(r[k], t) for r in rows)
               for k,t in columns.items() if k in fields}
    invalid = {k:v for k,v in invalid.items() if v}
    key = expected.get("primary_key", [])
    keys = [tuple(r[k] for k in key) for r in rows] if all(k in fields for k in key) and key else []
    duplicates = len(keys)-len(set(keys))
    return {"file": Path(path).name, "rows": len(rows), "missing_fields": missing,
            "added_fields": extra, "type_changed_fields": changed, "invalid_values": invalid,
            "duplicate_key_rows": duplicates, "compatible": not (missing or extra or changed or invalid)}

def verify_shared_checksums(root=ROOT):
    root = Path(root)
    checked = []
    for line in (root / "SHA256SUMS.txt").read_text().splitlines():
        digest, rel = line.split("  ", 1)
        # README may be maintained by the team. Manifest checks all immutable input assets.
        if not rel.startswith(("data/", "config/", "contracts/", "tests/oracles/")):
            continue
        path = root / rel
        if hashlib.sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Shared asset changed: {rel}")
        checked.append(rel)
    if not checked:
        raise ValueError("Empty shared input manifest")
    return checked
