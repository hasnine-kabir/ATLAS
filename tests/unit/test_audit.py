import sqlite3
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from atlas.contracts import Risk
from atlas.safety.audit import AuditLog


def test_audit_log_in_memory() -> None:
    """Verify writing and reading audit entries in SQLite."""
    audit = AuditLog(":memory:")

    audit.log_decision(
        utterance="open notepad",
        tool="open_app",
        args={"app": "notepad"},
        risk=Risk.SAFE,
        decision="approved",
        ok=True,
    )

    audit.log_decision(
        utterance="put pc to sleep",
        tool="sleep_pc",
        args={},
        risk=Risk.CONFIRM,
        decision="approved",
        ok=True,
    )

    audit.log_decision(
        utterance="format c drive",
        tool="shell",
        args={"cmd": "format c:"},
        risk=Risk.BLOCKED,
        decision="blocked",
        ok=False,
    )

    audit.log_decision(
        utterance="sleep",
        tool="sleep_pc",
        args={},
        risk=Risk.CONFIRM,
        decision="denied",
        ok=False,
    )

    audit.log_decision(
        utterance="sleep",
        tool="sleep_pc",
        args={},
        risk=Risk.CONFIRM,
        decision="timeout",
        ok=False,
    )

    entries = audit.get_entries()
    assert len(entries) == 5

    assert entries[0].tool == "open_app"
    assert entries[0].decision == "approved"
    assert entries[0].risk == "safe"
    assert entries[0].args == {"app": "notepad"}

    assert entries[2].tool == "shell"
    assert entries[2].decision == "blocked"
    assert entries[2].risk == "blocked"

    assert entries[3].decision == "denied"
    assert entries[4].decision == "timeout"


def test_audit_log_close_and_reopen(tmp_path: Path) -> None:
    """Audit log survives database reconnection."""
    db_file = tmp_path / "test_audit.db"
    log1 = AuditLog(str(db_file))
    log1.log_decision(
        utterance="sleep pc",
        tool="sleep_pc",
        args={},
        risk=Risk.CONFIRM,
        decision="approved",
        ok=True,
    )

    log2 = AuditLog(str(db_file))
    entries = log2.get_entries()
    assert len(entries) == 1
    assert entries[0].tool == "sleep_pc"
    log1.close()
    log2.close()


def test_audit_log_migrates_existing_schema(tmp_path: Path) -> None:
    db_file = tmp_path / "old.db"
    with sqlite3.connect(db_file) as connection:
        connection.execute(
            "CREATE TABLE audit_log (id INTEGER PRIMARY KEY, timestamp REAL, utterance TEXT, tool TEXT, args_json TEXT, risk TEXT, decision TEXT, ok INTEGER)"
        )
        connection.execute(
            "INSERT INTO audit_log VALUES (1, 100, 'sleep', 'sleep_pc', '{}', 'confirm', 'approved', 1)"
        )
    audit = AuditLog(db_file)
    audit.log_decision(
        "sleep",
        "sleep_pc",
        {},
        Risk.CONFIRM,
        "executed",
        ok=False,
        result="Failed to sleep.",
        timestamp=0.0,
    )
    entries = audit.get_entries()
    audit.close()
    assert entries[0].ok is True and entries[0].result is None
    assert entries[1].timestamp == 0.0
    assert entries[1].ok is False and entries[1].result == "Failed to sleep."


def test_audit_records_from_worker_threads_are_preserved() -> None:
    audit = AuditLog()

    def record(index: int) -> None:
        audit.log_decision(
            "open notepad",
            "open_app",
            {"index": index},
            Risk.SAFE,
            "executed",
            ok=True,
            timestamp=0,
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(record, range(12)))
    entries = audit.get_entries()
    audit.close()
    assert sorted(entry.args["index"] for entry in entries) == list(range(12))


def test_audit_supports_relative_nested_paths(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    audit = AuditLog(".\\nested\\deep\\audit.db")
    audit.log_decision("sleep", "sleep_pc", {}, Risk.CONFIRM, "denied", ok=False)
    audit.close()
    assert (tmp_path / "nested" / "deep" / "audit.db").is_file()
