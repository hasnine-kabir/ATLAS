"""Shared safety boundary for text, push-to-talk, and hands-free input."""

from __future__ import annotations

import logging
from collections.abc import Callable

from atlas.contracts import ToolResult
from atlas.nlu.contracts import Intent
from atlas.safety.audit import AuditLog
from atlas.safety.confirm import SafetyDecision, SafetyGate
from atlas.safety.risk import ToolRiskPolicy
from atlas.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


class CommandExecutor:
    """Execute only the action returned by the gate's current authorization."""

    def __init__(
        self,
        registry: ToolRegistry,
        gate: SafetyGate | None = None,
        *,
        before_execute: Callable[[], None] | None = None,
    ) -> None:
        self._registry = registry
        self._gate = gate if gate is not None else SafetyGate(ToolRiskPolicy(), AuditLog())
        self._before_execute = before_execute

    @property
    def has_pending_confirmation(self) -> bool:
        return self._gate.has_pending_confirmation

    @property
    def remaining_s(self) -> float | None:
        return self._gate.remaining_s

    def start_confirmation_window(self) -> None:
        self._gate.start_confirmation_window()

    def submit(self, intent: Intent, utterance: str) -> ToolResult:
        try:
            return self._apply(self._gate.evaluate(intent, utterance))
        except Exception:
            return self._audit_failure()

    def confirm(self, utterance: str) -> ToolResult:
        try:
            return self._apply(self._gate.handle_confirmation(utterance))
        except Exception:
            return self._audit_failure()

    def expire_pending(self) -> ToolResult | None:
        try:
            decision = self._gate.check_timeout()
            return self._apply(decision) if decision is not None else None
        except Exception:
            return self._audit_failure()

    def cancel_pending(self) -> None:
        try:
            self._gate.cancel_pending()
        except Exception:
            logger.exception("Could not audit cancellation.")

    def _apply(self, decision: SafetyDecision) -> ToolResult:
        if not decision.allowed or decision.intent is None:
            return ToolResult(ok=False, say=decision.prompt or decision.say)
        try:
            if self._before_execute is not None:
                self._before_execute()
            result = self._registry.execute(decision.intent)
        except Exception:
            logger.exception("Tool execution failed: %s", decision.intent.tool)
            result = ToolResult(ok=False, say="That action failed. Please try again.")
        try:
            self._gate.record_result(decision.intent, decision.utterance, result)
        except Exception:
            logger.exception("Could not record the tool result.")
            return ToolResult(ok=False, say=f"{result.say} I couldn't save the audit result.")
        return result

    def _audit_failure(self) -> ToolResult:
        logger.exception("Safety audit failed; action refused.")
        self.cancel_pending()
        return ToolResult(ok=False, say="I couldn't write the safety audit. No action was taken.")
