"""State machine governing the lifecycle of the ATLAS voice assistant."""

from __future__ import annotations

import logging
from collections.abc import Callable
from enum import StrEnum

logger = logging.getLogger(__name__)


class AssistantState(StrEnum):
    """Possible states for the ATLAS assistant."""

    IDLE = "IDLE"
    LISTENING = "LISTENING"
    TRANSCRIBING = "TRANSCRIBING"
    ROUTING = "ROUTING"
    CONFIRMING = "CONFIRMING"
    EXECUTING = "EXECUTING"
    SPEAKING = "SPEAKING"
    FOLLOW_UP = "FOLLOW_UP"
    MUTED = "MUTED"


class InvalidStateTransitionError(ValueError):
    """Raised when an illegal state machine transition is attempted."""


# Mapping of source state to allowed destination states
VALID_TRANSITIONS: dict[AssistantState, set[AssistantState]] = {
    AssistantState.IDLE: {
        AssistantState.LISTENING,
        AssistantState.MUTED,
    },
    AssistantState.LISTENING: {
        AssistantState.TRANSCRIBING,
        AssistantState.IDLE,
        AssistantState.MUTED,
    },
    AssistantState.TRANSCRIBING: {
        AssistantState.ROUTING,
        AssistantState.IDLE,
        AssistantState.MUTED,
    },
    AssistantState.ROUTING: {
        AssistantState.EXECUTING,
        AssistantState.CONFIRMING,
        AssistantState.SPEAKING,
        AssistantState.IDLE,
        AssistantState.MUTED,
    },
    AssistantState.CONFIRMING: {
        AssistantState.EXECUTING,
        AssistantState.SPEAKING,
        AssistantState.IDLE,
        AssistantState.MUTED,
    },
    AssistantState.EXECUTING: {
        AssistantState.SPEAKING,
        AssistantState.IDLE,
        AssistantState.MUTED,
    },
    AssistantState.SPEAKING: {
        AssistantState.IDLE,
        AssistantState.FOLLOW_UP,
        AssistantState.LISTENING,  # Barge-in
        AssistantState.MUTED,
    },
    AssistantState.FOLLOW_UP: {
        AssistantState.LISTENING,
        AssistantState.IDLE,
        AssistantState.MUTED,
    },
    AssistantState.MUTED: {
        AssistantState.IDLE,  # Unmute returns to IDLE
    },
}


class StateMachine:
    """Manages the current state of ATLAS and validates all transitions."""

    def __init__(self, initial_state: AssistantState = AssistantState.IDLE) -> None:
        self._state = initial_state
        self._listeners: list[Callable[[AssistantState, AssistantState], None]] = []

    @property
    def state(self) -> AssistantState:
        """The current assistant state."""
        return self._state

    def is_state(self, state: AssistantState) -> bool:
        """Check if the current state matches."""
        return self._state == state

    def add_listener(
        self,
        listener: Callable[[AssistantState, AssistantState], None],
    ) -> None:
        """Register a callback invoked on valid state transitions: `listener(old_state, new_state)`."""
        self._listeners.append(listener)

    def transition(self, new_state: AssistantState) -> None:
        """Attempt to transition to `new_state`.

        Raises `InvalidStateTransitionError` if the transition is disallowed.
        """
        allowed = VALID_TRANSITIONS.get(self._state, set())
        if new_state not in allowed:
            msg = f"Cannot transition from {self._state.value} to {new_state.value}"
            logger.error(msg)
            raise InvalidStateTransitionError(msg)

        old_state = self._state
        self._state = new_state
        logger.debug("State transition: %s -> %s", old_state.value, new_state.value)

        for listener in self._listeners:
            listener(old_state, new_state)
