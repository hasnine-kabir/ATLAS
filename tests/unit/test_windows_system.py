"""Intercept every native boundary before calling the system adapter."""

import sys
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from atlas.os_adapter.windows import WindowsOSAdapter


@pytest.fixture
def audio(monkeypatch):
    endpoint, utilities, com = MagicMock(), MagicMock(), MagicMock()
    utilities.GetSpeakers.return_value.EndpointVolume = endpoint
    monkeypatch.setitem(sys.modules, "comtypes", com)
    monkeypatch.setitem(sys.modules, "pycaw", SimpleNamespace())
    monkeypatch.setitem(sys.modules, "pycaw.pycaw", SimpleNamespace(AudioUtilities=utilities))
    return endpoint, utilities, com


@pytest.mark.parametrize(
    "scalar,expected", [(0.0, 0), (0.01, 1), (0.42, 42), (0.5, 50), (0.99, 99), (1.0, 100)]
)
def test_volume_reads_percentage_not_decibels(audio, scalar, expected) -> None:
    endpoint, _, com = audio
    endpoint.GetMasterVolumeLevelScalar.return_value = scalar
    assert WindowsOSAdapter().get_volume() == expected
    assert not endpoint.GetMasterVolumeLevel.called
    com.CoInitialize.assert_called_once()
    com.CoUninitialize.assert_called_once()


@pytest.mark.parametrize("level,scalar", [(-10, 0.0), (0, 0.0), (40, 0.4), (100, 1.0), (150, 1.0)])
def test_volume_writes_clamped_scalar(audio, level, scalar) -> None:
    endpoint, _, com = audio
    WindowsOSAdapter().set_volume(level)
    endpoint.SetMasterVolumeLevelScalar.assert_called_once_with(scalar, None)
    com.CoUninitialize.assert_called_once()


@pytest.mark.parametrize("muted", [True, False])
def test_native_mute(audio, muted) -> None:
    endpoint, _, _ = audio
    WindowsOSAdapter().set_muted(muted)
    endpoint.SetMute.assert_called_once_with(muted, None)


def test_missing_audio_device_still_uninitializes_com(audio) -> None:
    _, utilities, com = audio
    utilities.GetSpeakers.side_effect = OSError("No default speakers")
    with pytest.raises(OSError):
        WindowsOSAdapter().get_volume()
    com.CoUninitialize.assert_called_once()


def test_failed_volume_call_releases_endpoint_before_com_cleanup(audio) -> None:
    _, utilities, com = audio
    events = []

    class Endpoint:
        def GetMasterVolumeLevelScalar(self):
            raise OSError("Disconnected endpoint")

        def __del__(self):
            events.append("release")

    utilities.GetSpeakers.side_effect = lambda: SimpleNamespace(EndpointVolume=Endpoint())
    com.CoInitialize.side_effect = lambda: events.append("initialize")
    com.CoUninitialize.side_effect = lambda: events.append("uninitialize")
    with pytest.raises(OSError):
        WindowsOSAdapter().get_volume()
    assert events == ["initialize", "release", "uninitialize"]


@pytest.fixture
def brightness(monkeypatch):
    library = MagicMock()
    monkeypatch.setitem(sys.modules, "screen_brightness_control", library)
    return library


def test_brightness_reads_first_display(brightness) -> None:
    brightness.get_brightness.return_value = [35]
    assert WindowsOSAdapter().get_brightness() == 35
    brightness.get_brightness.assert_called_once_with(display=0)


@pytest.mark.parametrize("level,expected", [(-10, 0), (0, 0), (40, 40), (100, 100), (150, 100)])
def test_brightness_set_uses_same_display(brightness, level, expected) -> None:
    brightness.set_brightness.return_value = [expected]
    WindowsOSAdapter().set_brightness(level)
    brightness.set_brightness.assert_called_once_with(expected, display=0, no_return=False)


@pytest.mark.parametrize("method", ["get_brightness", "set_brightness"])
@pytest.mark.parametrize("result", [[], [None], None])
def test_unsupported_display_is_explicit(brightness, method, result) -> None:
    getattr(brightness, method).return_value = result
    with pytest.raises(NotImplementedError):
        if method == "get_brightness":
            WindowsOSAdapter().get_brightness()
        else:
            WindowsOSAdapter().set_brightness(40)


@pytest.mark.parametrize("success", [True, False])
def test_lock_checks_native_result_without_locking(success) -> None:
    library = MagicMock()
    library.LockWorkStation.return_value = int(success)
    with (
        patch("ctypes.WinDLL", return_value=library) as loader,
        patch("ctypes.windll.user32.LockWorkStation", library.LockWorkStation),
    ):
        if success:
            WindowsOSAdapter().lock()
        else:
            with pytest.raises(OSError):
                WindowsOSAdapter().lock()
    library.LockWorkStation.assert_called_once_with()
    loader.assert_called_once_with("user32.dll", use_last_error=True)
