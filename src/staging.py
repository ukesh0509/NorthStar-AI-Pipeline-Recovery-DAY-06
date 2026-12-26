"""Transactional local demo target. No production or raw-data writes."""
from contextlib import contextmanager
from pathlib import Path
from datetime import datetime, timezone
import sqlite3, json, hashlib

def _canonical(row):
    return json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=False)

class BatchStore:
    def __init__(self, path, *, sandbox, approved_by):
        if not str(approved_by).strip():
            raise PermissionError("Explicit human approval required")
        sandbox = Path(sandbox).resolve()
        path = Path(path).resolve()
        if not path.is_relative_to(sandbox) or path == sandbox:
            raise ValueError("Target must be within isolated demo sandbox")
        if any(path.is_relative_to(p.resolve()) for p in (sandbox / "data/raw", sandbox / "data/scenarios")):
            raise ValueError("Raw/scenario data is read-only")
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path, self.approver = path, approved_by
        with self.transaction() as db:
            db.execute("CREATE TABLE IF NOT EXISTS orders(order_id TEXT PRIMARY KEY, payload TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS batches(batch_id TEXT PRIMARY KEY, digest TEXT NOT NULL, row_count INTEGER NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS approval_audit(approver TEXT, timestamp TEXT, batch_id TEXT, action TEXT, before_rows INTEGER, after_rows INTEGER)")
    @contextmanager
    def transaction(self):
        db = sqlite3.connect(self.path, timeout=10)
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()
    def count(self):
        with self.transaction() as db:
            return db.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    def load(self, batch_id, rows, *, fail_after=None):
        if not batch_id or not str(batch_id).strip():
            raise ValueError("batch_id required")
        by_key = {}
        for row in rows:
            key = row.get("order_id")
            if not key or not key.strip():
                raise ValueError("Missing order_id")
            payload = _canonical(row)
            if key in by_key and by_key[key] != payload:
                raise ValueError(f"Conflicting duplicate: {key}")
            by_key[key] = payload
        digest = hashlib.sha256(_canonical(by_key).encode()).hexdigest()
        with self.transaction() as db:
            before = db.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
            prior = db.execute("SELECT digest FROM batches WHERE batch_id=?", (batch_id,)).fetchone()
            if prior and prior[0] != digest:
                raise ValueError("Batch ID reused with different content")
            inserted = 0
            for key, payload in sorted(by_key.items()):
                found = db.execute("SELECT payload FROM orders WHERE order_id=?", (key,)).fetchone()
                if found:
                    if found[0] != payload: raise ValueError(f"Target key conflict: {key}")
                elif prior:
                    raise ValueError(f"Completed batch target missing key: {key}")
                else:
                    db.execute("INSERT INTO orders VALUES(?,?)", (key,payload))
                    inserted += 1
                    if fail_after is not None and inserted >= fail_after:
                        raise RuntimeError("Controlled failure; transaction rolled back")
            if not prior:
                db.execute("INSERT INTO batches VALUES(?,?,?)", (batch_id,digest,len(by_key)))
            after = before + inserted
            db.execute("INSERT INTO approval_audit VALUES(?,?,?,?,?,?)",
                       (self.approver, datetime.now(timezone.utc).isoformat(), batch_id,
                        "replay" if prior else "load", before, after))
        return {"batch_id": batch_id, "input_rows": len(rows), "unique_input_rows": len(by_key),
                "duplicate_input_rows": len(rows)-len(by_key), "before_rows": before,
                "inserted_rows": inserted, "existing_keys_skipped": len(by_key)-inserted,
                "after_rows": after, "status": "REPLAY_SKIPPED" if prior else "COMMITTED"}
