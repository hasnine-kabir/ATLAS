"""Typed input obeys the same timeout and single-use gate as voice."""

from atlas.composer import ResponseComposer
from atlas.nlu.rules import RulesRouter
from atlas.os_adapter.fake import FakeOSAdapter
from atlas.safety.audit import AuditLog
from atlas.safety.clock import ManualClock
from atlas.safety.confirm import SafetyGate
from atlas.safety.execution import CommandExecutor
from atlas.safety.risk import ToolRiskPolicy
from atlas.text import run_text_session
from atlas.tools.registry import ToolRegistry
from atlas.tools.system import make_sleep_pc_handler
from atlas.tts.fake import FakeTextToSpeech


def test_typed_sleep_waits_for_separate_reply() -> None:
    adapter, clock, audit = FakeOSAdapter(), ManualClock(), AuditLog()
    registry = ToolRegistry()
    registry.register("sleep_pc", make_sleep_pc_handler(adapter))
    executor = CommandExecutor(registry, SafetyGate(ToolRiskPolicy(), audit, clock))
    lines = iter(["sleep, confirm", "confirm", "quit"])

    def read(timeout):
        line = next(lines)
        if line == "confirm":
            assert not adapter.slept
            assert timeout == 8
        return line

    run_text_session(RulesRouter({}), executor, ResponseComposer(FakeTextToSpeech()), read)
    assert adapter.slept
    assert audit.get_entries()[-1].decision == "executed"


def test_typed_silence_acknowledges_timeout_and_remains_usable() -> None:
    adapter, clock, audit = FakeOSAdapter(), ManualClock(), AuditLog()
    registry = ToolRegistry()
    registry.register("sleep_pc", make_sleep_pc_handler(adapter))
    executor = CommandExecutor(registry, SafetyGate(ToolRiskPolicy(), audit, clock))
    tts = FakeTextToSpeech()
    lines = iter(["sleep", None, "confirm", "quit"])

    def read(timeout):
        line = next(lines)
        if line is None:
            assert timeout == 8
            clock.advance(8)
        return line

    run_text_session(RulesRouter({}), executor, ResponseComposer(tts), read)
    assert not adapter.slept
    assert any("timed out" in text.lower() for text in tts.spoken)
    assert audit.get_entries()[-1].decision == "timeout"
