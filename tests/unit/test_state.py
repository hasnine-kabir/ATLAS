"""Unit tests for the ATLAS State Machine (Slice 4)."""

import pytest

from atlas.state import AssistantState, InvalidStateTransitionError, StateMachine


def test_state_machine_initial_state() -> None:
    sm = StateMachine()
    assert sm.state == AssistantState.IDLE
    assert sm.is_state(AssistantState.IDLE)
    assert sm.is_state(AssistantState.LISTENING) is False
    assert sm.is_state(AssistantState.MUTED) is False

    sm.transition(AssistantState.LISTENING)
    assert sm.is_state(AssistantState.IDLE) is False
    assert sm.is_state(AssistantState.LISTENING) is True


def test_state_machine_valid_full_cycle() -> None:
    sm = StateMachine()

    # IDLE -> LISTENING (wake word detected)
    sm.transition(AssistantState.LISTENING)
    assert sm.is_state(AssistantState.LISTENING)

    # LISTENING -> TRANSCRIBING (VAD silence endpoint reached)
    sm.transition(AssistantState.TRANSCRIBING)
    assert sm.is_state(AssistantState.TRANSCRIBING)

    # TRANSCRIBING -> ROUTING (transcript ready)
    sm.transition(AssistantState.ROUTING)
    assert sm.is_state(AssistantState.ROUTING)

    # ROUTING -> EXECUTING (safe tool selected)
    sm.transition(AssistantState.EXECUTING)
    assert sm.is_state(AssistantState.EXECUTING)

    # EXECUTING -> SPEAKING (tool executed, speaking result)
    sm.transition(AssistantState.SPEAKING)
    assert sm.is_state(AssistantState.SPEAKING)

    # SPEAKING -> IDLE (done speaking)
    sm.transition(AssistantState.IDLE)
    assert sm.is_state(AssistantState.IDLE)


def test_state_machine_empty_speech_cycle() -> None:
    sm = StateMachine()
    sm.transition(AssistantState.LISTENING)
    # Listening timeout / silence without speech returns directly to IDLE
    sm.transition(AssistantState.IDLE)
    assert sm.is_state(AssistantState.IDLE)


def test_state_machine_empty_transcript_cycle() -> None:
    sm = StateMachine()
    sm.transition(AssistantState.LISTENING)
    sm.transition(AssistantState.TRANSCRIBING)
    # Empty transcript aborts back to IDLE
    sm.transition(AssistantState.IDLE)
    assert sm.is_state(AssistantState.IDLE)


def test_state_machine_mute_and_unmute() -> None:
    sm = StateMachine()
    sm.transition(AssistantState.MUTED)
    assert sm.is_state(AssistantState.MUTED)

    # From MUTED, cannot go straight to LISTENING
    with pytest.raises(InvalidStateTransitionError):
        sm.transition(AssistantState.LISTENING)

    # Must unmute back to IDLE
    sm.transition(AssistantState.IDLE)
    assert sm.is_state(AssistantState.IDLE)


def test_state_machine_barge_in() -> None:
    sm = StateMachine()
    sm.transition(AssistantState.LISTENING)
    sm.transition(AssistantState.TRANSCRIBING)
    sm.transition(AssistantState.ROUTING)
    sm.transition(AssistantState.EXECUTING)
    sm.transition(AssistantState.SPEAKING)

    # While speaking, barge-in can trigger LISTENING or IDLE
    sm.transition(AssistantState.LISTENING)
    assert sm.state == AssistantState.LISTENING


def test_state_machine_invalid_transition_raises() -> None:
    sm = StateMachine()
    # Cannot jump straight from IDLE to SPEAKING or EXECUTING
    with pytest.raises(InvalidStateTransitionError):
        sm.transition(AssistantState.SPEAKING)
    with pytest.raises(InvalidStateTransitionError):
        sm.transition(AssistantState.EXECUTING)
    with pytest.raises(InvalidStateTransitionError):
        sm.transition(AssistantState.ROUTING)


def test_state_machine_transition_listener() -> None:
    sm = StateMachine()
    log: list[tuple[AssistantState, AssistantState]] = []

    sm.add_listener(lambda old_state, new_state: log.append((old_state, new_state)))

    sm.transition(AssistantState.LISTENING)
    sm.transition(AssistantState.TRANSCRIBING)

    assert log == [
        (AssistantState.IDLE, AssistantState.LISTENING),
        (AssistantState.LISTENING, AssistantState.TRANSCRIBING),
    ]
