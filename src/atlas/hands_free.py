"""Hands-free voice assistant coordinator (Slice 4).

Coordinates continuous audio stream processing, wake word detection,
chime feedback, in-RAM audio pre-roll, silence endpointing, and
state machine lifecycle.
"""

from __future__ import annotations

import logging
import time

from atlas.audio.chime import AudioSink, generate_chime_pcm
from atlas.audio.ring_buffer import AudioRingBuffer
from atlas.audio.vad import EndpointDetector
from atlas.audio.wake import WakeWordDetector
from atlas.composer import ResponseComposer
from atlas.contracts import ToolResult
from atlas.nlu.rules import RulesRouter
from atlas.state import AssistantState, StateMachine
from atlas.stt.base import SpeechToText
from atlas.telemetry import PerformanceMetrics, TelemetrySink
from atlas.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


class HandsFreeCoordinator:
    """Coordinates hands-free pipeline execution on incoming PCM audio frames."""

    def __init__(
        self,
        state_machine: StateMachine,
        wake_detector: WakeWordDetector,
        ring_buffer: AudioRingBuffer,
        endpoint_detector: EndpointDetector,
        stt: SpeechToText,
        router: RulesRouter,
        registry: ToolRegistry,
        composer: ResponseComposer,
        sink: AudioSink,
        telemetry: TelemetrySink,
        preroll_s: float = 0.5,
        vocabulary_hint: list[str] | None = None,
        chime_pcm: bytes | None = None,
    ) -> None:
        self._state_machine = state_machine
        self._wake_detector = wake_detector
        self._ring_buffer = ring_buffer
        self._endpoint_detector = endpoint_detector
        self._stt = stt
        self._router = router
        self._registry = registry
        self._composer = composer
        self._sink = sink
        self._telemetry = telemetry
        self._preroll_s = preroll_s
        self._vocabulary_hint = vocabulary_hint or []
        self._chime_pcm = chime_pcm if chime_pcm is not None else generate_chime_pcm()

    def process_frame(self, frame: bytes) -> None:
        """Process a single PCM frame according to current assistant state."""
        state = self._state_machine.state

        if state == AssistantState.MUTED:
            return

        if state == AssistantState.IDLE:
            self._handle_idle_frame(frame)
        elif state == AssistantState.LISTENING:
            self._handle_listening_frame(frame)

    def _handle_idle_frame(self, frame: bytes) -> None:
        self._ring_buffer.append(frame)
        if self._wake_detector.process_frame(frame):
            logger.info("Wake word detected! Playing chime and transitioning to LISTENING.")
            # 1. Play chime immediately
            self._sink.play(self._chime_pcm)

            # 2. Transition state
            self._state_machine.transition(AssistantState.LISTENING)

            # 3. Setup endpoint detector and feed pre-roll audio
            self._endpoint_detector.reset()
            preroll = self._ring_buffer.get_preroll(self._preroll_s)
            if preroll:
                self._endpoint_detector.process_frame(preroll)

    def _handle_listening_frame(self, frame: bytes) -> None:
        finished, has_speech = self._endpoint_detector.process_frame(frame)
        if not finished:
            return

        if not has_speech:
            logger.info("Silence timeout without speech. Returning to IDLE.")
            self._state_machine.transition(AssistantState.IDLE)
            self._reset_listening_state()
            return

        # Utterance complete with speech detected
        t_start_total = time.perf_counter()
        self._state_machine.transition(AssistantState.TRANSCRIBING)
        audio = self._endpoint_detector.get_audio()
        self._reset_listening_state()

        # 1. Transcribe
        t0 = time.perf_counter()
        transcript = self._stt.transcribe(
            audio,
            sample_rate=16000,
            vocabulary_hint=self._vocabulary_hint,
        )
        stt_ms = (time.perf_counter() - t0) * 1000.0

        if not transcript:
            logger.info("Empty transcript. Returning to IDLE.")
            self._state_machine.transition(AssistantState.IDLE)
            return

        # Clean leading wake word if present (e.g., 'atlas open notepad' -> 'open notepad')
        clean_transcript = transcript.strip()
        for prefix in ("atlas,", "atlas ", "atlas"):
            if clean_transcript.lower().startswith(prefix):
                clean_transcript = clean_transcript[len(prefix) :].strip()
                break

        # 2. Route
        self._state_machine.transition(AssistantState.ROUTING)
        t0 = time.perf_counter()
        intent = self._router.route(clean_transcript)
        nlu_ms = (time.perf_counter() - t0) * 1000.0

        if intent is None:
            logger.info("Unrecognized command: %s", clean_transcript)
            self._state_machine.transition(AssistantState.IDLE)
            self._composer.handle_result(ToolResult(ok=False, say="I'm not sure what you mean."))
            return

        # 3. Execute
        self._state_machine.transition(AssistantState.EXECUTING)
        t0 = time.perf_counter()
        result = self._registry.execute(intent)
        tool_ms = (time.perf_counter() - t0) * 1000.0

        # 4. Speak
        self._state_machine.transition(AssistantState.SPEAKING)
        t0 = time.perf_counter()
        self._composer.handle_result(result)
        tts_ms = (time.perf_counter() - t0) * 1000.0

        self._state_machine.transition(AssistantState.IDLE)

        # Record metrics
        total_ms = (time.perf_counter() - t_start_total) * 1000.0
        self._telemetry.record_performance(
            PerformanceMetrics(
                audio_ms=0.0,
                stt_ms=stt_ms,
                nlu_ms=nlu_ms,
                tool_ms=tool_ms,
                tts_ms=tts_ms,
                total_ms=total_ms,
                transcript_length=len(clean_transcript),
                intent=intent.tool,
            )
        )

    def _reset_listening_state(self) -> None:
        self._endpoint_detector.reset()
        self._wake_detector.reset()
        self._ring_buffer.clear()
