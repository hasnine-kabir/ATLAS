"""Windows 11 OS adapter using native APIs.

This adapter is the real implementation used at runtime.
"""

from __future__ import annotations

import logging
import os
import traceback
from collections.abc import Callable
from typing import Any, TypeVar

logger = logging.getLogger(__name__)
_T = TypeVar("_T")


class WindowsOSAdapter:
    """Concrete OS adapter for Windows 11."""

    def launch_app(self, target: str) -> None:
        """Launch *target* via ``os.startfile`` (executables, folders, URIs)."""
        logger.info("Launching: %s", target)
        os.startfile(target)

    @staticmethod
    def _with_volume(operation: Callable[[Any], _T]) -> _T:
        """Initialize COM on the calling thread and release its endpoint before cleanup."""
        import comtypes
        from pycaw.pycaw import AudioUtilities

        comtypes.CoInitialize()
        try:
            endpoint = AudioUtilities.GetSpeakers().EndpointVolume
            try:
                return operation(endpoint)
            except BaseException as exc:
                # An exception's completed call frames can retain the COM
                # pointer even after our local reference is deleted.
                traceback.clear_frames(exc.__traceback__)
                raise
            finally:
                del endpoint
        finally:
            comtypes.CoUninitialize()

    def get_volume(self) -> int:
        return self._with_volume(
            lambda endpoint: int(round(float(endpoint.GetMasterVolumeLevelScalar()) * 100))
        )

    def set_volume(self, level: int) -> None:
        level = max(0, min(100, level))
        self._with_volume(lambda endpoint: endpoint.SetMasterVolumeLevelScalar(level / 100.0, None))

    def set_muted(self, muted: bool) -> None:
        self._with_volume(lambda endpoint: endpoint.SetMute(muted, None))

    def get_brightness(self) -> int:
        import screen_brightness_control as sbc

        try:
            levels = sbc.get_brightness(display=0)
            if not levels or levels[0] is None:
                raise NotImplementedError("No supported display.")
            return int(levels[0])
        except Exception as exc:
            raise NotImplementedError(
                "Brightness control is not supported by this display."
            ) from exc

    def set_brightness(self, level: int) -> None:
        import screen_brightness_control as sbc

        try:
            levels = sbc.set_brightness(max(0, min(100, level)), display=0, no_return=False)
            if not levels or levels[0] is None:
                raise NotImplementedError("No supported display.")
        except Exception as exc:
            raise NotImplementedError(
                "Brightness control is not supported by this display."
            ) from exc

    def lock(self) -> None:
        import ctypes

        user32 = ctypes.WinDLL("user32.dll", use_last_error=True)
        lock = user32.LockWorkStation
        lock.argtypes = []
        lock.restype = ctypes.c_int
        if not lock():
            raise ctypes.WinError(ctypes.get_last_error())

    def sleep(self) -> None:
        """Put the Windows PC to sleep using PowrProf API."""
        import ctypes

        import win32api
        import win32con
        import win32security

        logger.info("Putting the PC to sleep...")
        power = ctypes.WinDLL("PowrProf.dll", use_last_error=True)
        suspend = power.SetSuspendState
        suspend.argtypes = [ctypes.c_ubyte, ctypes.c_ubyte, ctypes.c_ubyte]
        suspend.restype = ctypes.c_ubyte
        token = win32security.OpenProcessToken(
            win32api.GetCurrentProcess(),
            win32con.TOKEN_ADJUST_PRIVILEGES | win32con.TOKEN_QUERY,
        )
        try:
            privilege = win32security.LookupPrivilegeValue(None, win32security.SE_SHUTDOWN_NAME)
            previous = win32security.AdjustTokenPrivileges(
                token,
                False,
                [(privilege, win32con.SE_PRIVILEGE_ENABLED)],
            )
            try:
                error = win32api.GetLastError()
                if error:
                    raise OSError(error, "Windows did not grant the sleep privilege.")
                if not suspend(False, False, False):
                    raise ctypes.WinError(ctypes.get_last_error())
            finally:
                win32security.AdjustTokenPrivileges(token, False, previous)
        finally:
            token.Close()
