"""Unit tests for the Audio Ring Buffer (Slice 4)."""

import pytest

from atlas.audio.ring_buffer import AudioRingBuffer


def test_ring_buffer_init_empty() -> None:
    buf = AudioRingBuffer(capacity_seconds=2.0, sample_rate=16000, sample_width=2, channels=1)
    assert buf.get_all() == b""
    assert buf.duration_seconds == 0.0
    assert len(buf) == 0


def test_ring_buffer_append_and_get_all() -> None:
    buf = AudioRingBuffer(capacity_seconds=2.0, sample_rate=16000, sample_width=2, channels=1)
    # 1 second of audio at 16kHz 16-bit mono = 32000 bytes
    chunk = b"\x01\x00" * 16000
    buf.append(chunk)

    assert len(buf.get_all()) == 32000
    assert buf.duration_seconds == pytest.approx(1.0)
    assert len(buf) == 32000


def test_ring_buffer_capacity_eviction_boundary() -> None:
    # Capacity 1 second = 32000 bytes
    buf = AudioRingBuffer(capacity_seconds=1.0, sample_rate=16000, sample_width=2, channels=1)

    chunk_a = b"A" * 20000
    chunk_b = b"B" * 20000
    buf.append(chunk_a)
    buf.append(chunk_b)

    # Capacity is 32000, so 40000 total pushed -> oldest 8000 bytes dropped
    data = buf.get_all()
    assert len(data) == 32000
    assert data[:12000] == b"A" * 12000
    assert data[12000:] == b"B" * 20000


def test_ring_buffer_get_preroll_exact_and_partial() -> None:
    buf = AudioRingBuffer(capacity_seconds=3.0, sample_rate=16000, sample_width=2, channels=1)
    chunk = b"X" * 32000  # 1.0 second
    buf.append(chunk)

    # Request 0.5s pre-roll = 16000 bytes
    preroll = buf.get_preroll(duration_seconds=0.5)
    assert len(preroll) == 16000
    assert preroll == b"X" * 16000


def test_ring_buffer_get_preroll_exceeding_buffered() -> None:
    buf = AudioRingBuffer(capacity_seconds=3.0, sample_rate=16000, sample_width=2, channels=1)
    chunk = b"Y" * 16000  # 0.5 second
    buf.append(chunk)

    # Request 1.5s pre-roll when only 0.5s available -> should return full 0.5s without error
    preroll = buf.get_preroll(duration_seconds=1.5)
    assert len(preroll) == 16000
    assert preroll == b"Y" * 16000


def test_ring_buffer_clear() -> None:
    buf = AudioRingBuffer(capacity_seconds=2.0, sample_rate=16000, sample_width=2, channels=1)
    buf.append(b"12345678")
    assert len(buf) == 8
    buf.clear()
    assert len(buf) == 0
    assert buf.get_all() == b""
    assert buf.duration_seconds == 0.0


def test_ring_buffer_zero_or_negative_preroll() -> None:
    buf = AudioRingBuffer(capacity_seconds=1.0, sample_rate=16000, sample_width=2, channels=1)
    buf.append(b"12345678")
    assert buf.get_preroll(0.0) == b""
    assert buf.get_preroll(-1.0) == b""


def test_ring_buffer_bytes_per_second_and_empty_append() -> None:
    buf = AudioRingBuffer(capacity_seconds=1.0, sample_rate=16000, sample_width=2, channels=1)
    assert buf.bytes_per_second == 32000

    # Appending empty bytes should do nothing
    buf.append(b"")
    assert len(buf) == 0
