"""Fake OS adapter for deterministic testing.

Records every OS call instead of executing it, and can be configured
to simulate failures for specific targets.
"""

from __future__ import annotations


class FakeOSAdapter:
    """Records OS calls instead of executing them."""

    def __init__(self) -> None:
        self.launched: list[str] = []
        self._fail_on: set[str] = set()
        self.slept: bool = False
        self.fail_sleep: bool = False
        self.volume = 50
        self.brightness = 50
        self.muted = False
        self.locked = False
        self.brightness_supported = True
        self.fail_system: set[str] = set()
        self.system_calls: list[tuple[str, int | bool | None]] = []

    def set_fail_on(self, target: str) -> None:
        """Configure ``launch_app`` to raise ``OSError`` for *target*."""
        self._fail_on.add(target)

    def launch_app(self, target: str) -> None:
        """Record the launch; raise if configured to fail."""
        if target in self._fail_on:
            msg = f"Failed to launch {target}"
            raise OSError(msg)
        self.launched.append(target)

    def sleep(self) -> None:
        """Record sleep call; raise if configured to fail."""
        if self.fail_sleep:
            msg = "Failed to sleep PC"
            raise OSError(msg)
        self.slept = True

    def _system_call(self, operation: str, value: int | bool | None = None) -> None:
        self.system_calls.append((operation, value))
        if operation in self.fail_system:
            raise OSError(f"Failed to {operation}")
        if "brightness" in operation and not self.brightness_supported:
            raise NotImplementedError("Brightness is not supported by this display.")

    def get_volume(self) -> int:
        self._system_call("get_volume")
        return self.volume

    def set_volume(self, level: int) -> None:
        self._system_call("set_volume", level)
        self.volume = level

    def set_muted(self, muted: bool) -> None:
        self._system_call("set_muted", muted)
        self.muted = muted

    def get_brightness(self) -> int:
        self._system_call("get_brightness")
        return self.brightness

    def set_brightness(self, level: int) -> None:
        self._system_call("set_brightness", level)
        self.brightness = level

    def lock(self) -> None:
        self._system_call("lock")
        self.locked = True
