"""Hands-free voice assistant coordinator (Slice 4).

Coordinates continuous audio stream processing, wake word detection,
chime feedback, in-RAM audio pre-roll, silence endpointing, and
state machine lifecycle.
"""

from __future__ import annotations

import logging
import re
import time

from atlas.audio.chime import AudioSink, generate_chime_pcm
from atlas.audio.ring_buffer import AudioRingBuffer
from atlas.audio.vad import EndpointDetector
from atlas.audio.wake import WakeWordDetector
from atlas.composer import ResponseComposer
from atlas.contracts import ToolResult
from atlas.nlu.rules import RulesRouter
from atlas.safety.confirm import SafetyGate
from atlas.safety.execution import CommandExecutor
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
        safety_gate: SafetyGate | None = None,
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
        self._executor = CommandExecutor(
            registry,
            safety_gate,
            before_execute=lambda: self._state_machine.transition(AssistantState.EXECUTING),
        )
        self._composer = composer
        self._sink = sink
        self._telemetry = telemetry
        self._accept_frames_after = 0.0
        state_machine.add_listener(self._on_state_change)
        self._preroll_s = preroll_s
        self._vocabulary_hint = vocabulary_hint or []
        self._chime_pcm = chime_pcm if chime_pcm is not None else generate_chime_pcm()

    def process_frame(self, frame: bytes, *, captured_at: float | None = None) -> None:
        """Process a single PCM frame according to current assistant state."""
        state = self._state_machine.state

        if state == AssistantState.MUTED:
            return

        if self.poll_confirmation_timeout():
            return
        if captured_at is not None and captured_at < self._accept_frames_after:
            return

        try:
            if state == AssistantState.IDLE:
                self._handle_idle_frame(frame)
            elif state == AssistantState.LISTENING:
                self._handle_listening_frame(frame)
            elif state == AssistantState.CONFIRMING:
                self._handle_confirming_frame(frame)
        except Exception:
            logger.exception("Hands-free processing failed.")
            self._executor.cancel_pending()
            self._reset_listening_state()
            if self._state_machine.state != AssistantState.IDLE:
                self._state_machine.transition(AssistantState.IDLE)
            self._accept_frames_after = time.monotonic()
            try:
                self._composer.handle_result(
                    ToolResult(False, "I couldn't process that. Please try again.")
                )
            except Exception:
                logger.exception("Could not speak the error response.")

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
        clean_transcript = self._strip_wake_word(transcript)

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
        t0 = time.perf_counter()
        result = self._executor.submit(intent, clean_transcript)
        tool_ms = (time.perf_counter() - t0) * 1000.0

        # 4. Speak
        t0 = time.perf_counter()
        if self._executor.has_pending_confirmation:
            self._state_machine.transition(AssistantState.CONFIRMING)
            self._composer.handle_result(result)
            self._reset_listening_state()
            self._accept_frames_after = time.monotonic()
            self._executor.start_confirmation_window()
        else:
            self._speak_and_idle(result)
        tts_ms = (time.perf_counter() - t0) * 1000.0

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

    @staticmethod
    def _strip_wake_word(transcript: str) -> str:
        return re.sub(r"^(?:hey\s+)?atlas\b[\s,.:!?]*", "", transcript.strip(), flags=re.I)

    def _handle_confirming_frame(self, frame: bytes) -> None:
        finished, has_speech = self._endpoint_detector.process_frame(frame)
        if not finished:
            return
        audio = self._endpoint_detector.get_audio()
        self._reset_listening_state()
        if not has_speech:
            # Initial silence endpointing is shorter than the reply window.
            return
        transcript = self._stt.transcribe(
            audio, sample_rate=16000, vocabulary_hint=["confirm", "cancel"]
        )
        result = self._executor.confirm(self._strip_wake_word(transcript))
        self._speak_and_idle(result)

    def poll_confirmation_timeout(self) -> bool:
        """Expire silence even if the input stream has stopped yielding frames."""
        if self._state_machine.state != AssistantState.CONFIRMING:
            return False
        result = self._executor.expire_pending()
        if result is None:
            return False
        self._speak_and_idle(result)
        return True

    def _speak_and_idle(self, result: ToolResult) -> None:
        self._state_machine.transition(AssistantState.SPEAKING)
        try:
            self._composer.handle_result(result)
        except Exception:
            logger.exception("Could not speak the response; returning to idle.")
        finally:
            self._state_machine.transition(AssistantState.IDLE)
            self._reset_listening_state()
            self._accept_frames_after = time.monotonic()

    def _on_state_change(self, old: AssistantState, new: AssistantState) -> None:
        if new == AssistantState.MUTED:
            self._executor.cancel_pending()
            self._reset_listening_state()
            self._accept_frames_after = time.monotonic()

    def _reset_listening_state(self) -> None:
        self._endpoint_detector.reset()
        self._wake_detector.reset()
        self._ring_buffer.clear()
