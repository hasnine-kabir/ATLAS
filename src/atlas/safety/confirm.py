"""Single-use confirmation windows and auditable risk decisions."""

from __future__ import annotations

import math
from copy import deepcopy
from dataclasses import dataclass

from atlas.contracts import Risk, ToolResult
from atlas.nlu.contracts import Intent
from atlas.safety.audit import AuditLog
from atlas.safety.clock import Clock, SystemClock
from atlas.safety.risk import ToolRiskPolicy

AFFIRM_PHRASES = {"confirm", "yes", "go ahead", "proceed", "sure", "do it", "yep", "yeah"}
TOOL_PROMPTS = {
    "sleep_pc": "Put the PC to sleep? Say confirm to proceed.",
    "close_window": "Close this window? Say confirm to proceed.",
    "delete_file": "Delete this file? Say confirm to proceed.",
}


@dataclass(frozen=True)
class SafetyDecision:
    """An authorization, refusal, or request for a separate user reply."""

    allowed: bool
    needs_confirmation: bool = False
    prompt: str = ""
    say: str = ""
    intent: Intent | None = None
    utterance: str = ""


class SafetyGate:
    """Owns the pending action; caller-supplied args cannot replace it later."""

    def __init__(
        self,
        risk_policy: ToolRiskPolicy,
        audit_log: AuditLog,
        clock: Clock | None = None,
        timeout_s: float = 8.0,
    ) -> None:
        if not math.isfinite(timeout_s) or timeout_s <= 0:
            raise ValueError("Confirmation timeout must be finite and positive.")
        self._risk_policy = risk_policy
        self._audit_log = audit_log
        self._clock: Clock = clock if clock is not None else SystemClock()
        self._timeout_s = timeout_s
        self._pending_intent: Intent | None = None
        self._pending_utterance = ""
        self._pending_timestamp = 0.0

    @property
    def has_pending_confirmation(self) -> bool:
        return self._pending_intent is not None

    @property
    def remaining_s(self) -> float | None:
        """Time remaining on the monotonic clock, or None if no reply is due."""
        if not self.has_pending_confirmation:
            return None
        return max(0.0, self._timeout_s - (self._clock.now() - self._pending_timestamp))

    def evaluate(self, intent: Intent, utterance: str) -> SafetyDecision:
        self.cancel_pending()
        intent = deepcopy(intent)
        risk = self._risk_policy.get_risk(intent.tool)
        if risk == Risk.BLOCKED:
            self._log(intent, utterance, "blocked", ok=False)
            return SafetyDecision(allowed=False, say="This action is blocked for safety.")
        if risk == Risk.SAFE:
            self._log(intent, utterance, "approved")
            return SafetyDecision(allowed=True, intent=intent, utterance=utterance)

        self._log(intent, utterance, "confirmation_requested")
        self._pending_intent = intent
        self._pending_utterance = utterance
        self._pending_timestamp = self._clock.now()
        prompt = TOOL_PROMPTS.get(
            intent.tool, f"{intent.tool.replace('_', ' ').capitalize()}? Say confirm to proceed."
        )
        return SafetyDecision(allowed=False, needs_confirmation=True, prompt=prompt)

    def start_confirmation_window(self) -> None:
        """Start the reply deadline after the prompt has finished playing."""
        if self.has_pending_confirmation:
            self._pending_timestamp = self._clock.now()

    def check_timeout(self) -> SafetyDecision | None:
        remaining = self.remaining_s
        if remaining is not None and remaining <= 0:
            return self._finish_pending("timeout", "Confirmation timed out. Cancelled.")
        return None

    def cancel_pending(self) -> SafetyDecision | None:
        if not self.has_pending_confirmation:
            return None
        return self._finish_pending("denied", "Cancelled.")

    def handle_confirmation(self, utterance: str, *, source: str = "user") -> SafetyDecision:
        if not self.has_pending_confirmation:
            return SafetyDecision(allowed=False)
        expired = self.check_timeout()
        if expired is not None:
            return expired
        clean = " ".join(utterance.lower().strip().rstrip(".!?").split())
        if source == "user" and clean in AFFIRM_PHRASES:
            return self._finish_pending("approved", "", allowed=True)
        return self._finish_pending("denied", "Cancelled.")

    def _finish_pending(self, decision: str, say: str, *, allowed: bool = False) -> SafetyDecision:
        intent = self._pending_intent
        utterance = self._pending_utterance
        self._pending_intent = None
        self._pending_utterance = ""
        self._pending_timestamp = 0.0
        if intent is None:
            return SafetyDecision(allowed=False)
        self._log(intent, utterance, decision, ok=None if allowed else False)
        return SafetyDecision(allowed=allowed, say=say, intent=intent, utterance=utterance)

    def _log(
        self,
        intent: Intent,
        utterance: str,
        decision: str,
        *,
        ok: bool | None = None,
        result: str | None = None,
    ) -> None:
        # Audit timestamps are wall time; deadlines always use monotonic time.
        self._audit_log.log_decision(
            utterance=utterance,
            tool=intent.tool,
            args=intent.args,
            risk=self._risk_policy.get_risk(intent.tool),
            decision=decision,
            ok=ok,
            result=result,
        )

    def record_result(self, intent: Intent, utterance: str, result: ToolResult) -> None:
        self._log(intent, utterance, "executed", ok=result.ok, result=result.say)

    def close(self) -> None:
        self.cancel_pending()
        self._audit_log.close()
