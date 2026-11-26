"""Exercise the actual typed CLI without voices or native OS actions."""

from pathlib import Path

from atlas import __main__ as cli
from atlas.os_adapter.fake import FakeOSAdapter
from atlas.safety.audit import AuditLog


def test_repl_cancel_then_safe_command(tmp_path: Path, monkeypatch) -> None:
    adapter = FakeOSAdapter()
    db_path = tmp_path / "audit.db"
    lines = iter(["sleep, confirm", "cancel", "open notepad", "quit"])
    monkeypatch.setattr("builtins.input", lambda prompt: next(lines))
    monkeypatch.setattr(cli, "WindowsOSAdapter", lambda: adapter)
    monkeypatch.setattr(
        cli,
        "load_config",
        lambda: {
            "tts": {"enabled": False},
            "safety": {"audit_log": str(db_path)},
        },
    )
    monkeypatch.setattr(cli, "load_app_aliases", lambda: {"notepad": "notepad.exe"})
    assert cli.main(["--repl"]) == 0
    assert not adapter.slept
    assert adapter.launched == ["notepad.exe"]
    audit = AuditLog(db_path)
    assert [entry.decision for entry in audit.get_entries()] == [
        "confirmation_requested",
        "denied",
        "approved",
        "executed",
    ]
    audit.close()
