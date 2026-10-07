"""Voice Activity Detection (VAD) and endpointing for ATLAS."""

from __future__ import annotations

import math
import struct
from typing import Protocol


class VAD(Protocol):
    """Protocol for Voice Activity Detectors."""

    def is_speech(self, frame: bytes) -> bool:
        """Evaluate whether a single PCM frame contains speech."""
        ...

    def reset(self) -> None:
        """Reset internal detector state."""
        ...


class EnergyVAD:
    """Root-mean-square (RMS) energy-based VAD for 16-bit PCM audio."""

    def __init__(self, energy_threshold: int = 500) -> None:
        self._energy_threshold = energy_threshold

    def is_speech(self, frame: bytes) -> bool:
        """Check if frame energy exceeds threshold."""
        if not frame:
            return False
        # 16-bit signed PCM frames
        sample_count = len(frame) // 2
        if sample_count == 0:
            return False
        sum_sq = sum(val[0] * val[0] for val in struct.iter_unpack("<h", frame[: sample_count * 2]))
        rms = math.isqrt(sum_sq // sample_count)
        return rms >= self._energy_threshold

    def reset(self) -> None:
        """No internal state to reset."""
        pass


class FakeVAD:
    """Scriptable VAD for deterministic testing."""

    def __init__(self, speech: bool = False) -> None:
        self._speech = speech

    def set_speech(self, speech: bool) -> None:
        """Set next speech return value."""
        self._speech = speech

    def is_speech(self, frame: bytes) -> bool:
        return self._speech

    def reset(self) -> None:
        self._speech = False


class EndpointDetector:
    """Accumulates audio and detects utterance completion via silence endpointing."""

    def __init__(
        self,
        vad: VAD,
        silence_timeout_s: float = 0.7,
        max_duration_s: float = 8.0,
        sample_rate: int = 16000,
        sample_width: int = 2,
        channels: int = 1,
    ) -> None:
        self._vad = vad
        self._silence_timeout_s = silence_timeout_s
        self._max_duration_s = max_duration_s
        self._bytes_per_second = sample_rate * sample_width * channels

        self._has_speech = False
        self._silence_duration_s = 0.0
        self._total_duration_s = 0.0
        self._buffer = bytearray()

    @property
    def has_speech(self) -> bool:
        """Whether speech was detected in this listening window."""
        return self._has_speech

    def process_frame(self, frame: bytes) -> tuple[bool, bool]:
        """Process incoming PCM audio frame.

        Returns (is_finished, has_speech).
        """
        if not frame:
            return False, self._has_speech

        self._buffer.extend(frame)
        frame_duration = len(frame) / self._bytes_per_second
        self._total_duration_s += frame_duration

        speech = self._vad.is_speech(frame)
        if speech:
            self._has_speech = True
            self._silence_duration_s = 0.0
        else:
            self._silence_duration_s += frame_duration

        # 1. Max duration boundary
        if self._total_duration_s >= self._max_duration_s:
            return True, self._has_speech

        # 2. Utterance completed (speech followed by silence threshold)
        if self._has_speech and self._silence_duration_s >= self._silence_timeout_s:
            return True, True

        # 3. Initial silence timeout (no speech within silence timeout window)
        if not self._has_speech and self._silence_duration_s >= self._silence_timeout_s:
            return True, False

        return False, self._has_speech

    def get_audio(self) -> bytes:
        """Return all audio accumulated during this listening window."""
        return bytes(self._buffer)

    def reset(self) -> None:
        """Reset state for a fresh listening window."""
        self._has_speech = False
        self._silence_duration_s = 0.0
        self._total_duration_s = 0.0
        self._buffer.clear()
        self._vad.reset()
