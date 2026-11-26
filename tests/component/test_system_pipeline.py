"""System requests traverse the real voice loops with fake hardware."""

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
from atlas.runtime import build_command_runtime
from atlas.safety.audit import AuditLog
from atlas.safety.execution import CommandExecutor
from atlas.state import AssistantState, StateMachine
from atlas.stt.fake import FakeSpeechToText
from atlas.telemetry import FakeTelemetrySink
from atlas.tts.fake import FakeTextToSpeech


@pytest.mark.parametrize("mode", ["ptt", "hands-free"])
@pytest.mark.parametrize(
    "utterance,expected",
    [
        ("volume to forty", [("set_volume", 40)]),
        ("brightness up", [("get_brightness", None), ("set_brightness", 60)]),
        ("lock the pc", [("lock", None)]),
    ],
)
def test_voice_system_command(mode, utterance, expected, tmp_path) -> None:
    adapter, stt, tts = FakeOSAdapter(), FakeSpeechToText(), FakeTextToSpeech()
    db_path = tmp_path / "audit.db"
    registry, gate = build_command_runtime({"safety": {"audit_log": str(db_path)}}, adapter)
    router, telemetry = RulesRouter({}), FakeTelemetrySink()
    composer = ResponseComposer(tts)
    frame = b"\x10\x00" * 320
    stt.set_next_result(utterance)
    if mode == "ptt":
        source = FakeAudioSource()
        source.set_next_audio(frame)
        assert AtlasApp(
            source, stt, router, registry, composer, telemetry, safety_gate=gate
        ).run_once()
    else:
        state, vad = StateMachine(), FakeVAD()
        coordinator = HandsFreeCoordinator(
            state,
            FakeWakeDetector(trigger_after_frames=1),
            AudioRingBuffer(),
            EndpointDetector(vad, silence_timeout_s=0.1),
            stt,
            router,
            registry,
            composer,
            FakeAudioSink(),
            telemetry,
            safety_gate=gate,
            preroll_s=0,
        )
        coordinator.process_frame(frame)
        vad.set_speech(True)
        coordinator.process_frame(frame)
        vad.set_speech(False)
        for _ in range(6):
            coordinator.process_frame(frame)
        assert state.state == AssistantState.IDLE
    assert adapter.system_calls == expected
    assert tts.spoken and not any("say confirm" in text.lower() for text in tts.spoken)
    assert not gate.has_pending_confirmation
    gate.close()
    audit = AuditLog(db_path)
    assert audit.get_entries()[-1].ok is True
    audit.close()


def test_config_can_block_a_system_command(tmp_path) -> None:
    adapter = FakeOSAdapter()
    registry, gate = build_command_runtime(
        {
            "safety": {
                "audit_log": str(tmp_path / "audit.db"),
                "blocked_tools": ["lock_pc"],
            }
        },
        adapter,
    )
    executor = CommandExecutor(registry, gate)
    intent = RulesRouter({}).route("lock the pc")
    assert intent is not None
    assert not executor.submit(intent, "lock the pc").ok
    assert not adapter.system_calls
    gate.close()
