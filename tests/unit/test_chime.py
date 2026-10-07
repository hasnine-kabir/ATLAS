from unittest.mock import patch

from atlas.audio.chime import FakeAudioSink, SoundDeviceAudioSink, generate_chime_pcm


def test_generate_chime_pcm_properties() -> None:
    sample_rate = 16000
    duration_s = 0.15
    audio = generate_chime_pcm(frequency_hz=880.0, duration_s=duration_s, sample_rate=sample_rate)

    # 16kHz * 0.15s = 2400 samples * 2 bytes/sample = 4800 bytes
    expected_len = int(sample_rate * duration_s) * 2
    assert len(audio) == expected_len
    # Verify non-empty and non-silent
    assert any(b != 0 for b in audio)


def test_fake_audio_sink_play_and_record() -> None:
    sink = FakeAudioSink()
    assert len(sink.played_buffers) == 0

    chunk = b"\x01\x02\x03\x04"
    sink.play(chunk, sample_rate=16000)

    assert len(sink.played_buffers) == 1
    assert sink.played_buffers[0] == chunk

    sink.stop()
    assert sink.stopped is True


def test_sound_device_audio_sink() -> None:
    sink = SoundDeviceAudioSink(output_device=1)

    # Empty bytes does not invoke sounddevice
    sink.play(b"")

    with (
        patch("sounddevice.play") as mock_play,
        patch("sounddevice.wait") as mock_wait,
        patch("sounddevice.stop") as mock_stop,
    ):
        mock_play.return_value = None
        mock_wait.return_value = None
        mock_stop.return_value = None

        sink.play(b"\x00\x00" * 100, sample_rate=16000)
        assert mock_play.called
        assert mock_wait.called

        sink.stop()
        assert mock_stop.called
