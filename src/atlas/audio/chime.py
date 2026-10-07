"""Audio output sink and pleasant wake chime generation."""

from __future__ import annotations

import math
import struct
from typing import Protocol


class AudioSink(Protocol):
    """Protocol for audio output playback."""

    def play(self, audio_bytes: bytes, sample_rate: int = 16000) -> None:
        """Play PCM audio buffer."""
        ...

    def stop(self) -> None:
        """Immediately stop any current playback."""
        ...


class FakeAudioSink:
    """Scriptable audio sink that records played buffers in memory for tests."""

    def __init__(self) -> None:
        self.played_buffers: list[bytes] = []
        self.stopped: bool = False

    def play(self, audio_bytes: bytes, sample_rate: int = 16000) -> None:
        self.played_buffers.append(audio_bytes)

    def stop(self) -> None:
        self.stopped = True


class SoundDeviceAudioSink:
    """Native audio sink playing PCM frames via sounddevice."""

    def __init__(self, output_device: str | int | None = None) -> None:
        self._output_device = output_device

    def play(self, audio_bytes: bytes, sample_rate: int = 16000) -> None:
        if not audio_bytes:
            return
        import numpy as np
        import sounddevice as sd

        samples = np.frombuffer(audio_bytes, dtype=np.int16)
        sd.play(samples, samplerate=sample_rate, device=self._output_device)
        sd.wait()

    def stop(self) -> None:
        import sounddevice as sd

        sd.stop()


def generate_chime_pcm(
    frequency_hz: float = 880.0,
    duration_s: float = 0.15,
    sample_rate: int = 16000,
    max_amplitude: int = 12000,
) -> bytes:
    """Generate a clean sinusoidal chime tone with an exponential decay envelope.

    Produces raw 16-bit mono signed PCM in RAM without external asset files.
    """
    total_samples = int(sample_rate * duration_s)
    buffer = bytearray()

    decay_factor = 4.0 / total_samples

    for i in range(total_samples):
        # Sine wave with exponential decay envelope
        envelope = math.exp(-decay_factor * i)
        sample_val = int(
            max_amplitude * envelope * math.sin(2.0 * math.pi * frequency_hz * i / sample_rate)
        )
        buffer.extend(struct.pack("<h", sample_val))

    return bytes(buffer)
