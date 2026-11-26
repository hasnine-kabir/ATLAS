"""All input modes share one audited execution boundary."""

import pytest

from atlas.contracts import ToolResult
from atlas.nlu.contracts import Intent
from atlas.os_adapter.fake import FakeOSAdapter
from atlas.safety.audit import AuditLog
from atlas.safety.clock import ManualClock
from atlas.safety.confirm import SafetyGate
from atlas.safety.execution import CommandExecutor
from atlas.safety.risk import ToolRiskPolicy
from atlas.tools.apps import make_open_app_handler
from atlas.tools.registry import ToolRegistry
from atlas.tools.system import make_sleep_pc_handler


@pytest.fixture
def execution() -> tuple[CommandExecutor, FakeOSAdapter, AuditLog, ManualClock]:
    adapter = FakeOSAdapter()
    registry = ToolRegistry()
    registry.register("sleep_pc", make_sleep_pc_handler(adapter))
    registry.register("open_app", make_open_app_handler(adapter))
    registry.register("shell", lambda args: adapter.sleep())
    audit = AuditLog()
    clock = ManualClock()
    gate = SafetyGate(ToolRiskPolicy(), audit, clock)
    return CommandExecutor(registry, gate), adapter, audit, clock


def test_sleep_executes_only_after_separate_confirmation(execution) -> None:
    executor, adapter, audit, _ = execution
    prompt = executor.submit(Intent("sleep_pc", {}, "rule"), "sleep the pc, confirm")
    assert "say confirm" in prompt.say.lower()
    assert not adapter.slept
    assert executor.has_pending_confirmation
    result = executor.confirm("confirm")
    assert result.ok and adapter.slept
    assert not executor.has_pending_confirmation
    assert audit.get_entries()[-1].decision == "executed"
    assert audit.get_entries()[-1].ok is True
    assert audit.get_entries()[-1].result == result.say


def test_safe_failure_is_not_audited_as_success(execution) -> None:
    executor, adapter, audit, _ = execution
    adapter.set_fail_on("broken.exe")
    result = executor.submit(
        Intent("open_app", {"app": "broken", "target": "broken.exe"}, "rule"), "open broken"
    )
    assert not result.ok
    assert audit.get_entries()[-1].ok is False


def test_blocked_tool_never_reaches_registered_handler(execution) -> None:
    executor, adapter, audit, _ = execution
    result = executor.submit(Intent("shell", {}, "llm"), "run shell")
    assert not result.ok and not adapter.slept
    assert audit.get_entries()[-1].decision == "blocked"


def test_silence_expires_and_late_reply_cannot_execute(execution) -> None:
    executor, adapter, audit, clock = execution
    executor.submit(Intent("sleep_pc", {}, "rule"), "sleep")
    clock.advance(8)
    result = executor.expire_pending()
    assert result is not None and "timed out" in result.say.lower()
    assert not executor.confirm("confirm").ok
    assert not adapter.slept
    assert audit.get_entries()[-1].decision == "timeout"


def test_handler_exception_is_spoken_and_audited(execution) -> None:
    executor, _, audit, _ = execution

    def broken(args):
        raise OSError("adapter unavailable")

    executor._registry.register("open_app", broken)
    result = executor.submit(Intent("open_app", {}, "rule"), "open app")
    assert isinstance(result, ToolResult) and not result.ok
    assert audit.get_entries()[-1].ok is False


def test_audit_failure_prevents_execution(execution, monkeypatch) -> None:
    executor, adapter, audit, _ = execution

    def broken_audit(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(audit, "log_decision", broken_audit)
    result = executor.submit(
        Intent("open_app", {"app": "notepad", "target": "notepad.exe"}, "rule"), "open notepad"
    )
    assert not result.ok
    assert not adapter.launched


def test_confirmation_audit_failure_consumes_approval(execution, monkeypatch) -> None:
    executor, adapter, audit, _ = execution
    executor.submit(Intent("sleep_pc", {}, "rule"), "sleep")

    def broken_audit(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(audit, "log_decision", broken_audit)
    assert not executor.confirm("confirm").ok
    assert not executor.has_pending_confirmation
    assert not adapter.slept


def test_result_audit_failure_does_not_claim_no_action(execution, monkeypatch) -> None:
    executor, adapter, _, _ = execution

    def broken_result(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(executor._gate, "record_result", broken_result)
    result = executor.submit(
        Intent("open_app", {"app": "notepad", "target": "notepad.exe"}, "rule"), "open notepad"
    )
    assert adapter.launched == ["notepad.exe"]
    assert not result.ok
    assert "Opening Notepad" in result.say and "audit" in result.say


def test_new_command_cancels_old_approval(execution) -> None:
    executor, adapter, audit, _ = execution
    executor.submit(Intent("sleep_pc", {}, "rule"), "sleep")
    executor.submit(
        Intent("open_app", {"app": "notepad", "target": "notepad.exe"}, "rule"), "open notepad"
    )
    executor.confirm("confirm")
    assert not adapter.slept
    assert any(entry.decision == "denied" for entry in audit.get_entries())


def test_unknown_tool_is_audited_as_failed_after_confirmation(execution) -> None:
    executor, adapter, audit, _ = execution
    executor.submit(Intent("missing", {}, "rule"), "missing action")
    assert not executor.confirm("confirm").ok
    assert not adapter.slept
    assert audit.get_entries()[-1].decision == "executed"
    assert audit.get_entries()[-1].ok is False


def test_timeout_audit_failure_still_clears_pending_action(execution, monkeypatch) -> None:
    executor, adapter, audit, clock = execution
    executor.submit(Intent("sleep_pc", {}, "rule"), "sleep")

    def broken_audit(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(audit, "log_decision", broken_audit)
    clock.advance(8)
    result = executor.expire_pending()
    assert result is not None and not result.ok
    assert not adapter.slept and not executor.has_pending_confirmation


def test_cancellation_audit_failure_does_not_leave_approval(execution, monkeypatch) -> None:
    executor, adapter, audit, _ = execution
    executor.submit(Intent("sleep_pc", {}, "rule"), "sleep")

    def broken_audit(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(audit, "log_decision", broken_audit)
    executor.cancel_pending()
    assert not executor.has_pending_confirmation and not adapter.slept
