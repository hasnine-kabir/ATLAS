"""Unit tests for the SafetyGate and confirmation workflow (Slice 5)."""

import pytest

from atlas.contracts import Risk
from atlas.nlu.contracts import Intent
from atlas.safety.audit import AuditLog
from atlas.safety.clock import ManualClock
from atlas.safety.confirm import SafetyGate
from atlas.safety.risk import ToolRiskPolicy


@pytest.fixture
def clock() -> ManualClock:
    return ManualClock(initial_time=1000.0)


@pytest.fixture
def audit() -> AuditLog:
    return AuditLog(":memory:")


@pytest.fixture
def policy() -> ToolRiskPolicy:
    return ToolRiskPolicy(
        blocked_tools={"shell", "registry"},
        overrides={"open_app": Risk.SAFE, "sleep_pc": Risk.CONFIRM},
    )


@pytest.fixture
def gate(policy: ToolRiskPolicy, audit: AuditLog, clock: ManualClock) -> SafetyGate:
    return SafetyGate(
        risk_policy=policy,
        audit_log=audit,
        clock=clock,
        timeout_s=8.0,
    )


def test_safe_intent_allowed_immediately(gate: SafetyGate, audit: AuditLog) -> None:
    """Safe actions (e.g. open_app) proceed without asking confirmation."""
    intent = Intent(tool="open_app", args={"app": "notepad"}, source="rule", confidence=1.0)
    decision = gate.evaluate(intent, utterance="open notepad")

    assert decision.allowed is True
    assert decision.needs_confirmation is False
    assert decision.prompt == ""

    # Safe execution recorded in audit
    entries = audit.get_entries()
    assert len(entries) == 1
    assert entries[0].tool == "open_app"
    assert entries[0].decision == "approved"
    assert entries[0].risk == "safe"


def test_blocked_intent_refused_immediately(gate: SafetyGate, audit: AuditLog) -> None:
    """Blocked tools (e.g. shell) are refused and never proceed."""
    intent = Intent(tool="shell", args={"cmd": "format"}, source="rule", confidence=1.0)
    decision = gate.evaluate(intent, utterance="run format shell")

    assert decision.allowed is False
    assert decision.needs_confirmation is False
    assert "blocked" in decision.say.lower()

    # Blocked decision recorded in audit
    entries = audit.get_entries()
    assert len(entries) == 1
    assert entries[0].tool == "shell"
    assert entries[0].decision == "blocked"
    assert entries[0].risk == "blocked"
    assert entries[0].ok is False


def test_confirm_intent_requires_fresh_utterance(gate: SafetyGate, audit: AuditLog) -> None:
    """Risky tools enter confirmation flow with spoken prompt."""
    intent = Intent(tool="sleep_pc", args={}, source="rule", confidence=1.0)
    decision = gate.evaluate(intent, utterance="put the PC to sleep")

    assert decision.allowed is False
    assert decision.needs_confirmation is True
    assert "put the pc to sleep" in decision.prompt.lower()
    assert "say confirm to proceed" in decision.prompt.lower()

    # Request is recorded immediately, before the final decision.
    assert audit.get_entries()[0].decision == "confirmation_requested"


def test_anti_bypass_embedded_confirm_ignored(gate: SafetyGate, audit: AuditLog) -> None:
    """Saying 'sleep the pc, confirm' in the initial command does NOT bypass confirmation."""
    intent = Intent(tool="sleep_pc", args={}, source="rule", confidence=1.0)
    decision = gate.evaluate(intent, utterance="put the PC to sleep, confirm")

    # Must still demand a separate fresh confirmation utterance
    assert decision.allowed is False
    assert decision.needs_confirmation is True


@pytest.mark.parametrize("affirmation", ["confirm", "yes", "go ahead", "proceed", "sure"])
def test_confirm_flow_approved(
    gate: SafetyGate, audit: AuditLog, clock: ManualClock, affirmation: str
) -> None:
    """Fresh affirmative utterance approves the pending tool."""
    intent = Intent(tool="sleep_pc", args={}, source="rule", confidence=1.0)
    gate.evaluate(intent, utterance="put the PC to sleep")

    # User answers after 2.0s
    clock.advance(2.0)
    resp = gate.handle_confirmation(affirmation)

    assert resp.allowed is True
    assert resp.say == ""

    entries = audit.get_entries()
    assert len(entries) == 2
    assert entries[-1].tool == "sleep_pc"
    assert entries[-1].decision == "approved"
    assert entries[-1].risk == "confirm"


@pytest.mark.parametrize("denial", ["no", "cancel", "stop", "don't", "nevermind"])
def test_confirm_flow_denied(
    gate: SafetyGate, audit: AuditLog, clock: ManualClock, denial: str
) -> None:
    """Fresh negative utterance cancels the pending tool."""
    intent = Intent(tool="sleep_pc", args={}, source="rule", confidence=1.0)
    gate.evaluate(intent, utterance="put the PC to sleep")

    clock.advance(1.5)
    resp = gate.handle_confirmation(denial)

    assert resp.allowed is False
    assert "cancel" in resp.say.lower()

    entries = audit.get_entries()
    assert len(entries) == 2
    assert entries[-1].tool == "sleep_pc"
    assert entries[-1].decision == "denied"
    assert entries[-1].ok is False


def test_confirm_timeout_boundary_at_7_9s(
    gate: SafetyGate, audit: AuditLog, clock: ManualClock
) -> None:
    """Response at 7.9s is within the 8.0s window and succeeds."""
    intent = Intent(tool="sleep_pc", args={}, source="rule", confidence=1.0)
    gate.evaluate(intent, utterance="put the PC to sleep")

    clock.advance(7.9)
    resp = gate.handle_confirmation("confirm")

    assert resp.allowed is True
    entries = audit.get_entries()
    assert len(entries) == 2
    assert entries[-1].decision == "approved"


def test_confirm_timeout_boundary_at_8_1s(
    gate: SafetyGate, audit: AuditLog, clock: ManualClock
) -> None:
    """Response at 8.1s exceeds the 8.0s window and times out."""
    intent = Intent(tool="sleep_pc", args={}, source="rule", confidence=1.0)
    gate.evaluate(intent, utterance="put the PC to sleep")

    clock.advance(8.1)
    resp = gate.handle_confirmation("confirm")

    assert resp.allowed is False
    assert "timed out" in resp.say.lower() or "cancel" in resp.say.lower()

    entries = audit.get_entries()
    assert len(entries) == 2
    assert entries[-1].decision == "timeout"
    assert entries[-1].ok is False


def test_handle_confirmation_when_none_pending(gate: SafetyGate) -> None:
    """Responding when no confirmation is active returns cleanly."""
    resp = gate.handle_confirmation("confirm")
    assert resp.allowed is False
    assert resp.say == ""


@pytest.mark.parametrize("reply", ["yes don't", "confirm no", "yes after ten minutes", "surely"])
def test_affirmative_prefix_does_not_authorize(gate: SafetyGate, reply: str) -> None:
    gate.evaluate(Intent("sleep_pc", {}, "rule"), "sleep")
    assert gate.handle_confirmation(reply).allowed is False
    assert not gate.has_pending_confirmation


def test_confirmation_is_single_use(gate: SafetyGate) -> None:
    gate.evaluate(Intent("sleep_pc", {}, "rule"), "sleep")
    assert gate.handle_confirmation("confirm").allowed is True
    assert gate.handle_confirmation("confirm").allowed is False


def test_exact_deadline_expires_without_reply(gate: SafetyGate, clock: ManualClock) -> None:
    gate.evaluate(Intent("sleep_pc", {}, "rule"), "sleep")
    clock.advance(8.0)
    decision = gate.check_timeout()
    assert decision is not None
    assert not decision.allowed
    assert "timed out" in decision.say.lower()
    assert not gate.has_pending_confirmation


def test_prompt_playback_does_not_consume_reply_window(
    gate: SafetyGate, clock: ManualClock
) -> None:
    gate.evaluate(Intent("sleep_pc", {}, "rule"), "sleep")
    clock.advance(5.0)
    gate.start_confirmation_window()
    clock.advance(7.9)
    assert gate.handle_confirmation("confirm").allowed is True


@pytest.mark.parametrize("source", ["llm", "web", "user_content", "zuser"])
def test_llm_text_cannot_confirm(gate: SafetyGate, source: str) -> None:
    gate.evaluate(Intent("sleep_pc", {}, "rule"), "sleep")
    assert gate.handle_confirmation("confirm", source=source).allowed is False


def test_user_source_value_does_not_depend_on_string_identity(gate: SafetyGate) -> None:
    gate.evaluate(Intent("sleep_pc", {}, "rule"), "sleep")
    assert gate.handle_confirmation("confirm", source="".join(["us", "er"])).allowed is True


def test_short_positive_timeout_still_has_a_reply_window(
    policy: ToolRiskPolicy, audit: AuditLog
) -> None:
    clock = ManualClock()
    gate = SafetyGate(policy, audit, clock, timeout_s=0.5)
    gate.evaluate(Intent("sleep_pc", {}, "rule"), "sleep")
    clock.advance(0.49)
    assert gate.handle_confirmation("confirm").allowed
    gate.evaluate(Intent("sleep_pc", {}, "rule"), "sleep")
    clock.advance(0.6)
    assert gate.remaining_s == 0
    assert not gate.handle_confirmation("confirm").allowed


def test_pending_args_are_snapshotted(gate: SafetyGate) -> None:
    intent = Intent("delete_file", {"path": "original.txt"}, "rule")
    gate.evaluate(intent, "delete original.txt")
    intent.args["path"] = "changed.txt"
    decision = gate.handle_confirmation("confirm")
    assert decision.intent is not None
    assert decision.intent.args == {"path": "original.txt"}


def test_requested_decision_is_audited(gate: SafetyGate, audit: AuditLog) -> None:
    gate.evaluate(Intent("sleep_pc", {}, "rule"), "sleep")
    entry = audit.get_entries()[-1]
    assert entry.decision == "confirmation_requested"
    assert entry.ok is None


@pytest.mark.parametrize("timeout", [0, -1, float("nan"), float("inf")])
def test_invalid_confirmation_timeout_is_rejected(
    policy: ToolRiskPolicy, audit: AuditLog, timeout: float
) -> None:
    with pytest.raises(ValueError):
        SafetyGate(policy, audit, timeout_s=timeout)
