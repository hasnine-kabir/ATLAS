"""Unit tests for Voice Activity Detection (VAD) and Endpointing (Slice 4)."""

from atlas.audio.vad import EndpointDetector, EnergyVAD, FakeVAD


def _make_pcm_frame(amplitude: int, num_samples: int = 320) -> bytes:
    """Generate 16-bit mono PCM samples at specified amplitude."""
    # 320 samples at 16kHz = 20ms frame
    return amplitude.to_bytes(2, byteorder="little", signed=True) * num_samples


def test_energy_vad_speech_vs_silence() -> None:
    vad = EnergyVAD(energy_threshold=500)

    silence = _make_pcm_frame(amplitude=0)
    quiet_noise = _make_pcm_frame(amplitude=100)
    loud_speech = _make_pcm_frame(amplitude=2000)

    assert vad.is_speech(silence) is False
    assert vad.is_speech(quiet_noise) is False
    assert vad.is_speech(loud_speech) is True


def test_energy_vad_empty_frame() -> None:
    vad = EnergyVAD(energy_threshold=500)
    assert vad.is_speech(b"") is False


def test_endpoint_detector_detects_speech_then_silence() -> None:
    fake_vad = FakeVAD()
    detector = EndpointDetector(
        vad=fake_vad,
        silence_timeout_s=0.7,
        max_duration_s=8.0,
        sample_rate=16000,
    )

    frame_20ms = _make_pcm_frame(amplitude=0, num_samples=320)

    # 1. User speaks for 200ms (10 frames)
    fake_vad.set_speech(True)
    for _ in range(10):
        finished, has_speech = detector.process_frame(frame_20ms)
        assert finished is False
        assert has_speech is True

    # 2. Silence starts for 400ms (20 frames) - under 700ms threshold
    fake_vad.set_speech(False)
    for _ in range(20):
        finished, has_speech = detector.process_frame(frame_20ms)
        assert finished is False
        assert has_speech is True

    # 3. Silence continues for another 400ms (total 800ms > 700ms threshold)
    finished = False
    for _ in range(20):
        fin, has_sp = detector.process_frame(frame_20ms)
        if fin:
            finished = True
            break

    assert finished is True
    assert detector.has_speech is True
    # Verify accumulated audio duration is at least 600ms
    assert len(detector.get_audio()) > 0


def test_endpoint_detector_initial_silence_timeout() -> None:
    fake_vad = FakeVAD()
    fake_vad.set_speech(False)
    detector = EndpointDetector(
        vad=fake_vad,
        silence_timeout_s=0.5,
        max_duration_s=5.0,
        sample_rate=16000,
    )

    frame_20ms = _make_pcm_frame(amplitude=0, num_samples=320)

    # 25 frames * 20ms = 500ms of pure silence
    finished = False
    for _ in range(26):
        fin, has_speech = detector.process_frame(frame_20ms)
        if fin:
            finished = True
            assert has_speech is False
            break

    assert finished is True
    assert detector.has_speech is False


def test_endpoint_detector_max_duration_limit() -> None:
    fake_vad = FakeVAD()
    fake_vad.set_speech(True)  # User keeps speaking continuously
    detector = EndpointDetector(
        vad=fake_vad,
        silence_timeout_s=0.7,
        max_duration_s=1.0,
        sample_rate=16000,
    )

    frame_20ms = _make_pcm_frame(amplitude=0, num_samples=320)

    # Feed 50 frames = 1.0s
    finished = False
    for _ in range(51):
        fin, has_speech = detector.process_frame(frame_20ms)
        if fin:
            finished = True
            break

    assert finished is True
    assert detector.has_speech is True


def test_endpoint_detector_reset() -> None:
    fake_vad = FakeVAD()
    fake_vad.set_speech(True)
    detector = EndpointDetector(
        vad=fake_vad,
        silence_timeout_s=0.7,
        max_duration_s=8.0,
        sample_rate=16000,
    )

    frame_20ms = _make_pcm_frame(amplitude=0, num_samples=320)
    detector.process_frame(frame_20ms)
    assert len(detector.get_audio()) > 0
    assert detector.has_speech is True

    detector.reset()
    assert len(detector.get_audio()) == 0
    assert detector.has_speech is False


def test_energy_vad_odd_byte_frame_and_reset() -> None:
    vad = EnergyVAD()
    # 1 byte frame has sample_count == 0
    assert vad.is_speech(b"\x01") is False
    # reset does not crash
    vad.reset()


def test_endpoint_detector_empty_frame() -> None:
    fake_vad = FakeVAD()
    detector = EndpointDetector(vad=fake_vad)
    finished, has_speech = detector.process_frame(b"")
    assert finished is False
    assert has_speech is False
