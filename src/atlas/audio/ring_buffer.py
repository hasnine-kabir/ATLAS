"""Thread-safe in-memory ring buffer for audio frames.

Keeps a bounded window of raw PCM audio strictly in RAM for wake-word
pre-roll and VAD processing. Never writes to disk.
"""

from __future__ import annotations

import threading


class AudioRingBuffer:
    """Fixed-capacity circular audio buffer holding PCM frames in memory."""

    def __init__(
        self,
        capacity_seconds: float = 2.0,
        sample_rate: int = 16000,
        sample_width: int = 2,
        channels: int = 1,
    ) -> None:
        self._sample_rate = sample_rate
        self._sample_width = sample_width
        self._channels = channels
        self._bytes_per_second = sample_rate * sample_width * channels
        self._max_bytes = max(1, int(capacity_seconds * self._bytes_per_second))

        self._buffer = bytearray()
        self._lock = threading.Lock()

    @property
    def bytes_per_second(self) -> int:
        """Bytes consumed per second of audio."""
        return self._bytes_per_second

    @property
    def duration_seconds(self) -> float:
        """Current duration of buffered audio in seconds."""
        with self._lock:
            return len(self._buffer) / self._bytes_per_second

    def append(self, data: bytes) -> None:
        """Append raw PCM audio frames to the buffer, evicting the oldest frames if full."""
        if not data:
            return
        with self._lock:
            self._buffer.extend(data)
            if len(self._buffer) > self._max_bytes:
                del self._buffer[: len(self._buffer) - self._max_bytes]

    def get_all(self) -> bytes:
        """Return all currently buffered audio bytes."""
        with self._lock:
            return bytes(self._buffer)

    def get_preroll(self, duration_seconds: float) -> bytes:
        """Return the most recent `duration_seconds` of buffered audio bytes.

        If requested duration exceeds the currently buffered duration, returns
        all currently buffered bytes. Returns empty bytes if duration <= 0.
        """
        if duration_seconds <= 0:
            return b""
        with self._lock:
            needed_bytes = int(duration_seconds * self._bytes_per_second)
            if needed_bytes >= len(self._buffer):
                return bytes(self._buffer)
            return bytes(self._buffer[-needed_bytes:])

    def clear(self) -> None:
        """Discard all buffered audio."""
        with self._lock:
            self._buffer.clear()

    def __len__(self) -> int:
        """Return current buffer size in bytes."""
        with self._lock:
            return len(self._buffer)
