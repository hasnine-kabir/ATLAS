"""Acceptance/Component tests for the Hands-Free voice loop (Slice 4)."""

import pytest

from atlas.audio.chime import FakeAudioSink
from atlas.audio.ring_buffer import AudioRingBuffer
from atlas.audio.vad import EndpointDetector, FakeVAD
from atlas.audio.wake import FakeWakeDetector
from atlas.composer import ResponseComposer
from atlas.contracts import ToolResult
from atlas.hands_free import HandsFreeCoordinator
from atlas.nlu.rules import RulesRouter
from atlas.state import AssistantState, StateMachine
from atlas.stt.fake import FakeSpeechToText
from atlas.telemetry import FakeTelemetrySink
from atlas.tools.registry import ToolRegistry
from atlas.tts.fake import FakeTextToSpeech


def _make_pcm_frame(num_samples: int = 320) -> bytes:
    return b"\x10\x00" * num_samples


@pytest.fixture
def state_machine() -> StateMachine:
    return StateMachine()


@pytest.fixture
def fake_wake() -> FakeWakeDetector:
    return FakeWakeDetector()


@pytest.fixture
def fake_vad() -> FakeVAD:
    return FakeVAD()


@pytest.fixture
def fake_stt() -> FakeSpeechToText:
    return FakeSpeechToText()


@pytest.fixture
def fake_sink() -> FakeAudioSink:
    return FakeAudioSink()


@pytest.fixture
def fake_tts() -> FakeTextToSpeech:
    return FakeTextToSpeech()


@pytest.fixture
def router() -> RulesRouter:
    return RulesRouter({"notepad": "notepad.exe"})


@pytest.fixture
def registry() -> ToolRegistry:
    reg = ToolRegistry()
    reg.register("open_app", lambda args: ToolResult(ok=True, say="Opening Notepad."))
    return reg


@pytest.fixture
def coordinator(
    state_machine: StateMachine,
    fake_wake: FakeWakeDetector,
    fake_vad: FakeVAD,
    fake_stt: FakeSpeechToText,
    fake_sink: FakeAudioSink,
    fake_tts: FakeTextToSpeech,
    router: RulesRouter,
    registry: ToolRegistry,
) -> HandsFreeCoordinator:
    ring_buf = AudioRingBuffer(capacity_seconds=2.0)
    endpoint = EndpointDetector(vad=fake_vad, silence_timeout_s=0.2, max_duration_s=2.0)
    composer = ResponseComposer(fake_tts)
    telemetry = FakeTelemetrySink()

    return HandsFreeCoordinator(
        state_machine=state_machine,
        wake_detector=fake_wake,
        ring_buffer=ring_buf,
        endpoint_detector=endpoint,
        stt=fake_stt,
        router=router,
        registry=registry,
        composer=composer,
        sink=fake_sink,
        telemetry=telemetry,
        preroll_s=0.5,
    )


def test_hands_free_happy_path(
    coordinator: HandsFreeCoordinator,
    state_machine: StateMachine,
    fake_wake: FakeWakeDetector,
    fake_vad: FakeVAD,
    fake_stt: FakeSpeechToText,
    fake_sink: FakeAudioSink,
    fake_tts: FakeTextToSpeech,
) -> None:
    transitions: list[tuple[AssistantState, AssistantState]] = []
    state_machine.add_listener(lambda o, n: transitions.append((o, n)))

    frame = _make_pcm_frame()

    # 1. Background frames while IDLE
    coordinator.process_frame(frame)
    coordinator.process_frame(frame)
    assert state_machine.is_state(AssistantState.IDLE)

    # 2. Wake word detected
    fake_wake.set_trigger_after(1)
    fake_stt.set_next_result("atlas open notepad")

    coordinator.process_frame(frame)
    assert state_machine.is_state(AssistantState.LISTENING)
    assert len(fake_sink.played_buffers) == 1  # Chime played

    # 3. User speaks command (VAD True)
    fake_vad.set_speech(True)
    for _ in range(5):
        coordinator.process_frame(frame)

    # 4. User stops speaking, silence endpoint reached
    fake_vad.set_speech(False)
    # Endpoint silence timeout is 0.2s = 10 frames of 20ms
    for _ in range(12):
        coordinator.process_frame(frame)

    # Coordinator should have transitioned all the way through execution back to IDLE
    assert state_machine.is_state(AssistantState.IDLE)
    assert fake_tts.spoken == ["Opening Notepad."]

    expected_transitions = [
        (AssistantState.IDLE, AssistantState.LISTENING),
        (AssistantState.LISTENING, AssistantState.TRANSCRIBING),
        (AssistantState.TRANSCRIBING, AssistantState.ROUTING),
        (AssistantState.ROUTING, AssistantState.EXECUTING),
        (AssistantState.EXECUTING, AssistantState.SPEAKING),
        (AssistantState.SPEAKING, AssistantState.IDLE),
    ]
    assert transitions == expected_transitions


def test_hands_free_silence_timeout_without_speech(
    coordinator: HandsFreeCoordinator,
    state_machine: StateMachine,
    fake_wake: FakeWakeDetector,
    fake_vad: FakeVAD,
    fake_sink: FakeAudioSink,
    fake_tts: FakeTextToSpeech,
) -> None:
    frame = _make_pcm_frame()

    # Wake word triggers
    fake_wake.set_trigger_after(1)
    coordinator.process_frame(frame)
    assert state_machine.is_state(AssistantState.LISTENING)
    assert len(fake_sink.played_buffers) == 1

    # User stays silent (VAD False)
    fake_vad.set_speech(False)
    for _ in range(12):
        coordinator.process_frame(frame)

    # Should safely return to IDLE without speaking or executing anything
    assert state_machine.is_state(AssistantState.IDLE)
    assert len(fake_tts.spoken) == 0


def test_hands_free_unknown_command(
    coordinator: HandsFreeCoordinator,
    state_machine: StateMachine,
    fake_wake: FakeWakeDetector,
    fake_vad: FakeVAD,
    fake_stt: FakeSpeechToText,
    fake_tts: FakeTextToSpeech,
) -> None:
    frame = _make_pcm_frame()
    fake_wake.set_trigger_after(1)
    fake_stt.set_next_result("atlas what is the weather in wonderland")

    coordinator.process_frame(frame)
    assert state_machine.is_state(AssistantState.LISTENING)

    fake_vad.set_speech(True)
    coordinator.process_frame(frame)
    fake_vad.set_speech(False)
    for _ in range(12):
        coordinator.process_frame(frame)

    assert state_machine.is_state(AssistantState.IDLE)
    # Unknown rule spoken notification
    assert any("not sure" in s.lower() for s in fake_tts.spoken)


def test_hands_free_muted_state(
    coordinator: HandsFreeCoordinator,
    state_machine: StateMachine,
    fake_wake: FakeWakeDetector,
) -> None:
    frame = _make_pcm_frame()
    state_machine.transition(AssistantState.MUTED)
    fake_wake.set_trigger_after(1)

    coordinator.process_frame(frame)
    # Should ignore frame and remain in MUTED
    assert state_machine.is_state(AssistantState.MUTED)


def test_hands_free_empty_transcript(
    coordinator: HandsFreeCoordinator,
    state_machine: StateMachine,
    fake_wake: FakeWakeDetector,
    fake_vad: FakeVAD,
    fake_stt: FakeSpeechToText,
    fake_tts: FakeTextToSpeech,
) -> None:
    frame = _make_pcm_frame()
    fake_wake.set_trigger_after(1)
    fake_stt.set_next_result("")  # empty transcript

    coordinator.process_frame(frame)
    assert state_machine.is_state(AssistantState.LISTENING)

    fake_vad.set_speech(True)
    coordinator.process_frame(frame)
    fake_vad.set_speech(False)
    for _ in range(12):
        coordinator.process_frame(frame)

    assert state_machine.is_state(AssistantState.IDLE)
    assert len(fake_tts.spoken) == 0
