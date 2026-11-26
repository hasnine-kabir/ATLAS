"""SQLite audit storage for safety decisions and executed actions."""

from __future__ import annotations

import json
import os
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from atlas.contracts import Risk


@dataclass(frozen=True)
class AuditEntry:
    """A single immutable record of a safety evaluation or action."""

    timestamp: float
    utterance: str
    tool: str
    args: dict[str, Any]
    risk: str
    decision: str
    ok: bool | None = None
    result: str | None = None


class AuditLog:
    """Thread-safe SQLite storage recording all gated and executed tool actions."""

    def __init__(self, db_path: str | Path = ":memory:") -> None:
        self._db_path = os.path.expandvars(os.path.expanduser(str(db_path)))
        if self._db_path != ":memory:":
            Path(self._db_path).parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self._db_path, check_same_thread=False)
        self._create_schema()

    def _create_schema(self) -> None:
        with self._conn:
            self._conn.execute(
                """
                CREATE TABLE IF NOT EXISTS audit_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp REAL NOT NULL,
                    utterance TEXT NOT NULL,
                    tool TEXT NOT NULL,
                    args_json TEXT NOT NULL,
                    risk TEXT NOT NULL,
                    decision TEXT NOT NULL,
                    ok INTEGER,
                    result TEXT
                )
                """
            )
            columns = {row[1] for row in self._conn.execute("PRAGMA table_info(audit_log)")}
            if "result" not in columns:
                self._conn.execute("ALTER TABLE audit_log ADD COLUMN result TEXT")

    def log_decision(
        self,
        utterance: str,
        tool: str,
        args: dict[str, Any],
        risk: Risk | str,
        decision: str,
        ok: bool | None = None,
        timestamp: float | None = None,
        result: str | None = None,
    ) -> None:
        """Write a new audit entry to SQLite."""
        ts = timestamp if timestamp is not None else time.time()
        risk_str = risk.value if isinstance(risk, Risk) else str(risk)
        args_json = json.dumps(args)
        ok_int = int(ok) if ok is not None else None

        with self._lock, self._conn:
            self._conn.execute(
                """
                INSERT INTO audit_log (timestamp, utterance, tool, args_json, risk, decision, ok, result)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (ts, utterance, tool, args_json, risk_str, decision, ok_int, result),
            )

    def get_entries(self) -> list[AuditEntry]:
        """Retrieve all recorded audit entries in chronological order."""
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT timestamp, utterance, tool, args_json, risk, decision, ok, result
                FROM audit_log
                ORDER BY id ASC
                """
            ).fetchall()
        entries: list[AuditEntry] = []
        for row in rows:
            ts, utterance, tool, args_json, risk, decision, ok_int, result = row
            entries.append(
                AuditEntry(
                    timestamp=ts,
                    utterance=utterance,
                    tool=tool,
                    args=json.loads(args_json),
                    risk=risk,
                    decision=decision,
                    ok=bool(ok_int) if ok_int is not None else None,
                    result=result,
                )
            )
        return entries

    def close(self) -> None:
        """Close database connection."""
        with self._lock:
            self._conn.close()
