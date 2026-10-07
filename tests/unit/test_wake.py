"""Unit tests for Wake Word Detection (Slice 4)."""

from typing import Any

from atlas.audio.wake import FakeWakeDetector, KeywordWakeDetector


def test_fake_wake_detector_scripted_trigger() -> None:
    detector = FakeWakeDetector(trigger_after_frames=3)

    assert detector.process_frame(b"frame1") is False
    assert detector.process_frame(b"frame2") is False
    assert detector.process_frame(b"frame3") is True
    # Once triggered, stays False on subsequent frames unless reset
    assert detector.process_frame(b"frame4") is False

    detector.reset()
    detector.set_trigger_after(1)
    assert detector.process_frame(b"frame1") is True


def test_keyword_wake_detector_exact_and_fuzzy() -> None:
    class DummySTT:
        def __init__(self, transcript: str) -> None:
            self.transcript = transcript

        def transcribe(self, audio: bytes, **kwargs: Any) -> str:
            return self.transcript

    # Should match "atlas", "hey atlas", "ok atlas"
    stt_atlas = DummySTT("atlas open notepad")
    detector = KeywordWakeDetector(stt=stt_atlas, keyword="atlas")
    assert detector.check_wake(b"audio_bytes") is True

    stt_other = DummySTT("open chrome please")
    detector2 = KeywordWakeDetector(stt=stt_other, keyword="atlas")
    assert detector2.check_wake(b"audio_bytes") is False

    # Edge cases
    assert detector2.check_wake(b"") is False
    assert detector2.process_frame(b"") is False
    assert detector2.process_frame(b"frame") is False
    detector2.reset()


def test_keyword_wake_detector_streaming_vad() -> None:
    from atlas.audio.vad import FakeVAD

    class DummySTT:
        def __init__(self, transcript: str) -> None:
            self.transcript = transcript

        def transcribe(self, audio: bytes, **kwargs: Any) -> str:
            return self.transcript

    vad = FakeVAD()
    stt = DummySTT("atlas")
    detector = KeywordWakeDetector(
        stt=stt,
        keyword="atlas",
        vad=vad,
        min_speech_frames=3,
        silence_trigger_frames=3,
    )

    frame = b"\x10\x00" * 160

    # Speech frames
    vad.set_speech(True)
    for _ in range(3):
        assert detector.process_frame(frame) is False

    # Silence frames: trigger after 3 silence frames
    vad.set_speech(False)
    assert detector.process_frame(frame) is False
    assert detector.process_frame(frame) is False
    assert detector.process_frame(frame) is True

    # Test non-matching keyword
    stt.transcript = "hello world"
    vad.set_speech(True)
    for _ in range(3):
        assert detector.process_frame(frame) is False
    vad.set_speech(False)
    assert detector.process_frame(frame) is False
    assert detector.process_frame(frame) is False
    assert detector.process_frame(frame) is False
