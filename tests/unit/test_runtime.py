"""Runtime wiring must register sleep and persist safety decisions."""

from pathlib import Path

import pytest

from atlas.contracts import Risk
from atlas.nlu.contracts import Intent
from atlas.nlu.rules import RulesRouter
from atlas.os_adapter.fake import FakeOSAdapter
from atlas.runtime import build_command_runtime, build_composer
from atlas.safety.audit import AuditLog
from atlas.safety.execution import CommandExecutor
from atlas.safety.risk import get_default_risk


def test_runtime_registers_sleep_and_honors_config(tmp_path: Path) -> None:
    db_path = tmp_path / "deep" / "nested" / "audit.db"
    adapter = FakeOSAdapter()
    registry, gate = build_command_runtime(
        {
            "assistant": {"confirm_timeout_s": 3},
            "safety": {"audit_log": str(db_path), "blocked_tools": ["open_app"]},
        },
        adapter,
    )
    executor = CommandExecutor(registry, gate)
    executor.submit(
        Intent("open_app", {"app": "notepad", "target": "notepad.exe"}, "rule"), "open notepad"
    )
    assert not adapter.launched
    executor.submit(Intent("sleep_pc", {}, "rule"), "sleep")
    assert 0 < executor.remaining_s <= 3
    executor.confirm("confirm")
    gate.close()
    assert adapter.slept
    audit = AuditLog(db_path)
    entries = audit.get_entries()
    audit.close()
    assert entries[0].decision == "blocked"
    assert entries[-1].ok is True
    assert entries[-1].timestamp > 1_700_000_000


def test_disabled_speech_needs_no_voice_engine() -> None:
    composer = build_composer({"tts": {"enabled": False}})
    from atlas.contracts import ToolResult

    composer.handle_result(ToolResult(True, "hello"))


@pytest.mark.parametrize(
    "utterance,tool,expected_calls",
    [
        ("volume to forty", "set_volume", [("set_volume", 40)]),
        ("a bit lower", "change_volume", [("get_volume", None), ("set_volume", 45)]),
        ("mute", "mute", [("set_muted", True)]),
        ("brightness to forty", "set_brightness", [("set_brightness", 40)]),
        (
            "brightness down",
            "change_brightness",
            [("get_brightness", None), ("set_brightness", 40)],
        ),
        ("lock the pc", "lock_pc", [("lock", None)]),
    ],
)
def test_system_commands_are_registered_safe_and_audited(
    tmp_path, utterance, tool, expected_calls
) -> None:
    adapter = FakeOSAdapter()
    db_path = tmp_path / "audit.db"
    registry, gate = build_command_runtime({"safety": {"audit_log": str(db_path)}}, adapter)
    executor = CommandExecutor(registry, gate)
    intent = RulesRouter({}).route(utterance)
    assert intent is not None and intent.tool == tool
    assert get_default_risk(tool) == Risk.SAFE
    assert executor.submit(intent, utterance).ok
    assert not executor.has_pending_confirmation
    assert adapter.system_calls == expected_calls
    gate.close()
    audit = AuditLog(db_path)
    entry = audit.get_entries()[-1]
    audit.close()
    assert entry.tool == tool and entry.risk == "safe"
    assert entry.decision == "executed" and entry.ok is True
