"""Adapter contract tests without model downloads or microphone access."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest


def test_whisper_transcribes_with_real_info_shape() -> None:
    pytest.importorskip("faster_whisper")
    from atlas.stt.faster_whisper import FasterWhisperSTT

    model = MagicMock()
    model.transcribe.return_value = (
        iter([SimpleNamespace(text=" open notepad ")]),
        SimpleNamespace(language="en", language_probability=1.0, duration=0.1),
    )
    with patch("atlas.stt.faster_whisper.WhisperModel", return_value=model):
        stt = FasterWhisperSTT()
        assert stt.transcribe(b"\x00\x00" * 1600, 16000) == "open notepad"


def test_keyword_detector_uses_stt_sample_rate_contract() -> None:
    from atlas.audio.wake import KeywordWakeDetector
    from atlas.stt.fake import FakeSpeechToText

    stt = FakeSpeechToText()
    stt.set_next_result("Atlas open notepad")
    assert KeywordWakeDetector(stt).check_wake(b"\x00\x00" * 1600)
