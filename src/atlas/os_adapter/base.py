"""Abstract port for operating system interactions.

Concrete adapters (``WindowsOSAdapter``, ``FakeOSAdapter``) implement this
protocol so that core logic never touches the OS directly.
"""

from __future__ import annotations

from typing import Protocol


class OSAdapter(Protocol):
    """Port for operating system interactions."""

    def launch_app(self, target: str) -> None:
        """Launch an application by executable name, path, or URI protocol."""
        ...

    def sleep(self) -> None:
        """Put the computer into sleep/suspend state."""
        ...

    def get_volume(self) -> int:
        """Read the default audio endpoint's volume as a percentage."""
        ...

    def set_volume(self, level: int) -> None:
        """Set volume to a clamped percentage."""
        ...

    def set_muted(self, muted: bool) -> None:
        """Mute or unmute the default audio endpoint."""
        ...

    def get_brightness(self) -> int:
        """Read the first detected display; raise if unsupported."""
        ...

    def set_brightness(self, level: int) -> None:
        """Set brightness on the same display; raise if unsupported."""
        ...

    def lock(self) -> None:
        """Request a workstation lock."""
        ...
