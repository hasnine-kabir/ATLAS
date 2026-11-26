"""Real router, gate, registry and coordinator with fake hardware only."""

from dataclasses import dataclass

import pytest

from atlas.app import AtlasApp
from atlas.audio.chime import FakeAudioSink
from atlas.audio.fake import FakeAudioSource
from atlas.audio.ring_buffer import AudioRingBuffer
from atlas.audio.vad import EndpointDetector, FakeVAD
from atlas.audio.wake import FakeWakeDetector
from atlas.composer import ResponseComposer
from atlas.hands_free import HandsFreeCoordinator
from atlas.nlu.rules import RulesRouter
from atlas.os_adapter.fake import FakeOSAdapter
from atlas.safety.audit import AuditLog
from atlas.safety.clock import ManualClock
from atlas.safety.confirm import SafetyGate
from atlas.safety.risk import ToolRiskPolicy
from atlas.state import AssistantState, StateMachine
from atlas.stt.fake import FakeSpeechToText
from atlas.telemetry import FakeTelemetrySink
from atlas.tools.apps import make_open_app_handler
from atlas.tools.registry import ToolRegistry
from atlas.tools.system import make_sleep_pc_handler
from atlas.tts.fake import FakeTextToSpeech

FRAME = b"\x10\x00" * 320


@dataclass
class Pipeline:
    adapter: FakeOSAdapter
    stt: FakeSpeechToText
    tts: FakeTextToSpeech
    clock: ManualClock
    audit: AuditLog
    gate: SafetyGate
    router: RulesRouter
    registry: ToolRegistry
    state: StateMachine
    wake: FakeWakeDetector
    vad: FakeVAD
    coordinator: HandsFreeCoordinator

    def say(self, text: str, *, wake: bool = False) -> None:
        self.stt.set_next_result(text)
        if wake:
            self.wake.set_trigger_after(1)
            self.coordinator.process_frame(FRAME)
        self.vad.set_speech(True)
        self.coordinator.process_frame(FRAME)
        self.vad.set_speech(False)
        for _ in range(6):
            self.coordinator.process_frame(FRAME)


@pytest.fixture
def pipeline() -> Pipeline:
    adapter = FakeOSAdapter()
    stt, tts = FakeSpeechToText(), FakeTextToSpeech()
    clock, audit = ManualClock(), AuditLog()
    gate = SafetyGate(ToolRiskPolicy(), audit, clock)
    router = RulesRouter({"notepad": "notepad.exe"})
    registry = ToolRegistry()
    registry.register("open_app", make_open_app_handler(adapter))
    registry.register("sleep_pc", make_sleep_pc_handler(adapter))
    state, wake, vad = StateMachine(), FakeWakeDetector(), FakeVAD()
    coordinator = HandsFreeCoordinator(
        state,
        wake,
        AudioRingBuffer(),
        EndpointDetector(vad, silence_timeout_s=0.1),
        stt,
        router,
        registry,
        ResponseComposer(tts),
        FakeAudioSink(),
        FakeTelemetrySink(),
        safety_gate=gate,
        preroll_s=0,
    )
    return Pipeline(
        adapter, stt, tts, clock, audit, gate, router, registry, state, wake, vad, coordinator
    )


@pytest.mark.parametrize(
    "reply,expected",
    [
        ("confirm", True),
        ("yes", True),
        ("go ahead", True),
        ("cancel", False),
        ("no", False),
        ("", False),
        ("yes don't", False),
    ],
)
def test_hands_free_sleep_requires_new_reply(
    pipeline: Pipeline, reply: str, expected: bool
) -> None:
    pipeline.say("Atlas, put the pc to sleep, confirm", wake=True)
    assert pipeline.state.state == AssistantState.CONFIRMING
    assert not pipeline.adapter.slept
    assert "say confirm" in pipeline.tts.spoken[-1].lower()
    pipeline.say(reply)
    assert pipeline.adapter.slept is expected
    assert pipeline.state.state == AssistantState.IDLE
    assert not pipeline.gate.has_pending_confirmation


def test_hands_free_silence_waits_for_eight_second_deadline(pipeline: Pipeline) -> None:
    pipeline.say("sleep", wake=True)
    pipeline.clock.advance(7.9)
    for _ in range(20):
        pipeline.coordinator.process_frame(FRAME)
    assert pipeline.state.state == AssistantState.CONFIRMING
    pipeline.clock.advance(0.1)
    pipeline.coordinator.poll_confirmation_timeout()
    assert pipeline.state.state == AssistantState.IDLE
    assert not pipeline.adapter.slept
    assert pipeline.audit.get_entries()[-1].decision == "timeout"


def test_muting_discards_pending_confirmation(pipeline: Pipeline) -> None:
    pipeline.say("sleep", wake=True)
    pipeline.state.transition(AssistantState.MUTED)
    pipeline.state.transition(AssistantState.IDLE)
    pipeline.say("confirm", wake=True)
    assert not pipeline.adapter.slept
    assert not pipeline.gate.has_pending_confirmation


def test_audio_captured_before_prompt_cannot_confirm(pipeline: Pipeline) -> None:
    pipeline.say("sleep", wake=True)
    pipeline.stt.set_next_result("confirm")
    pipeline.vad.set_speech(True)
    pipeline.coordinator.process_frame(FRAME, captured_at=0)
    pipeline.vad.set_speech(False)
    for _ in range(6):
        pipeline.coordinator.process_frame(FRAME, captured_at=0)
    assert not pipeline.adapter.slept
    assert pipeline.state.state == AssistantState.CONFIRMING


def test_ptt_uses_same_confirmation_gate(pipeline: Pipeline) -> None:
    source = FakeAudioSource()
    source.set_next_audio(FRAME)
    app = AtlasApp(
        source,
        pipeline.stt,
        pipeline.router,
        pipeline.registry,
        ResponseComposer(pipeline.tts),
        FakeTelemetrySink(),
        safety_gate=pipeline.gate,
    )
    pipeline.stt.set_next_result("sleep, confirm")
    app.run_once()
    assert not pipeline.adapter.slept
    pipeline.stt.set_next_result("confirm")
    app.run_once()
    assert pipeline.adapter.slept
    assert pipeline.audit.get_entries()[-1].ok is True


def test_ptt_empty_confirmation_cancels(pipeline: Pipeline) -> None:
    source = FakeAudioSource()
    source.set_next_audio(FRAME)
    app = AtlasApp(
        source,
        pipeline.stt,
        pipeline.router,
        pipeline.registry,
        ResponseComposer(pipeline.tts),
        FakeTelemetrySink(),
        safety_gate=pipeline.gate,
    )
    pipeline.stt.set_next_result("sleep")
    app.run_once()
    pipeline.stt.set_next_result("")
    app.run_once()
    assert not pipeline.adapter.slept
    assert not pipeline.gate.has_pending_confirmation
    assert "cancel" in pipeline.tts.spoken[-1].lower()


def test_failed_primary_and_fallback_prompt_cancel_sleep(pipeline: Pipeline) -> None:
    from atlas.tts.fallback import FallbackTTS

    secondary = FakeTextToSpeech()
    pipeline.tts.set_fail()
    secondary.set_fail()
    pipeline.coordinator._composer = ResponseComposer(FallbackTTS(pipeline.tts, secondary))
    pipeline.say("sleep", wake=True)
    assert pipeline.state.state == AssistantState.IDLE
    assert not pipeline.gate.has_pending_confirmation
    pipeline.say("confirm", wake=True)
    assert not pipeline.adapter.slept


def test_timeout_speech_failure_keeps_loop_alive(pipeline: Pipeline) -> None:
    pipeline.say("sleep", wake=True)
    pipeline.tts.set_fail()
    pipeline.clock.advance(8)
    assert pipeline.coordinator.poll_confirmation_timeout()
    assert pipeline.state.state == AssistantState.IDLE
    assert not pipeline.gate.has_pending_confirmation
