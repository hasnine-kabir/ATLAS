"""Wake word detection interfaces and adapters for ATLAS."""

from __future__ import annotations

import logging
from typing import Any, Protocol

from atlas.audio.vad import VAD

logger = logging.getLogger(__name__)


class WakeWordDetector(Protocol):
    """Protocol for wake word detectors."""

    def process_frame(self, frame: bytes) -> bool:
        """Process incoming audio frame and return True if wake word detected."""
        ...

    def reset(self) -> None:
        """Reset internal detector state."""
        ...


class FakeWakeDetector:
    """Scriptable wake word detector for deterministic tests."""

    def __init__(self, trigger_after_frames: int | None = None) -> None:
        self._trigger_after = trigger_after_frames
        self._frame_count = 0
        self._triggered = False

    def set_trigger_after(self, frames: int) -> None:
        """Configure detector to trigger after `frames` calls."""
        self._trigger_after = frames
        self._frame_count = 0
        self._triggered = False

    def process_frame(self, frame: bytes) -> bool:
        """Return True when frame count matches trigger target."""
        if self._triggered or self._trigger_after is None:
            return False

        self._frame_count += 1
        if self._frame_count >= self._trigger_after:
            self._triggered = True
            self._trigger_after = None
            return True
        return False

    def reset(self) -> None:
        """Reset internal frame counter."""
        self._frame_count = 0
        self._triggered = False
        self._trigger_after = None


class KeywordWakeDetector:
    """Keyword wake detector matching transcript against a target wake phrase."""

    def __init__(
        self,
        stt: Any,
        keyword: str = "atlas",
        vad: VAD | None = None,
        min_speech_frames: int = 5,
        silence_trigger_frames: int = 8,
    ) -> None:
        self._stt = stt
        self._keyword = keyword.lower().strip()
        self._vad = vad
        self._min_speech_frames = min_speech_frames
        self._silence_trigger_frames = silence_trigger_frames
        self._buffer = bytearray()
        self._speech_count = 0
        self._silence_count = 0

    def check_wake(self, audio: bytes) -> bool:
        """Transcribe audio and check if the keyword is present."""
        if not audio:
            return False
        transcript = self._stt.transcribe(audio, sample_rate=16000).lower()
        return self._keyword in transcript

    def process_frame(self, frame: bytes) -> bool:
        """Process incoming frame using VAD + STT keyword match."""
        if not frame or self._vad is None:
            return False

        is_speech = self._vad.is_speech(frame)
        if is_speech:
            self._buffer.extend(frame)
            self._speech_count += 1
            self._silence_count = 0
        elif self._speech_count >= self._min_speech_frames:
            self._buffer.extend(frame)
            self._silence_count += 1
            if self._silence_count >= self._silence_trigger_frames:
                audio = bytes(self._buffer)
                self.reset()
                return self.check_wake(audio)
        return False

    def reset(self) -> None:
        """Reset internal frame accumulation."""
        self._buffer.clear()
        self._speech_count = 0
        self._silence_count = 0
