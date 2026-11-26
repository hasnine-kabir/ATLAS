"""System level tool handlers: sleep_pc, etc. (Slice 5)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any, Literal

from atlas.contracts import ToolResult
from atlas.os_adapter.base import OSAdapter

logger = logging.getLogger(__name__)


def make_sleep_pc_handler(
    adapter: OSAdapter,
) -> Callable[[dict[str, Any]], ToolResult]:
    """Create a tool handler for sleep_pc."""

    def handle_sleep(args: dict[str, Any]) -> ToolResult:
        if args:
            return ToolResult(ok=False, say="Sleep does not accept any arguments.")
        try:
            adapter.sleep()
            return ToolResult(ok=True, say="Putting the PC to sleep.")
        except Exception as e:
            logger.error("Failed to put PC to sleep: %s", e)
            return ToolResult(ok=False, say="Failed to put the PC to sleep.")

    return handle_sleep


def make_level_handler(
    adapter: OSAdapter,
    control: Literal["volume", "brightness"],
    *,
    relative: bool = False,
) -> Callable[[dict[str, Any]], ToolResult]:
    """Bind a validated percentage adjustment to the selected OS port."""
    getter = adapter.get_volume if control == "volume" else adapter.get_brightness
    setter = adapter.set_volume if control == "volume" else adapter.set_brightness
    key = "delta" if relative else "level"

    def handle(args: dict[str, Any]) -> ToolResult:
        if set(args) != {key} or type(args[key]) is not int:
            return ToolResult(False, f"{control.capitalize()} requires one integer {key}.")
        try:
            requested = getter() + args[key] if relative else args[key]
            level = max(0, min(100, requested))
            setter(level)
        except NotImplementedError:
            return ToolResult(
                False, f"{control.capitalize()} control is not supported by this device."
            )
        except Exception:
            logger.exception("Could not change %s.", control)
            return ToolResult(False, f"I couldn't change the {control}. Please check the device.")
        return ToolResult(True, f"{control.capitalize()} set to {level} percent.", {"level": level})

    return handle


def make_mute_handler(adapter: OSAdapter) -> Callable[[dict[str, Any]], ToolResult]:
    def handle(args: dict[str, Any]) -> ToolResult:
        if set(args) != {"muted"} or type(args["muted"]) is not bool:
            return ToolResult(False, "Mute requires a true or false value.")
        try:
            adapter.set_muted(args["muted"])
        except Exception:
            logger.exception("Could not change audio mute.")
            return ToolResult(False, "I couldn't change audio mute. Please check the device.")
        return ToolResult(True, "Audio muted." if args["muted"] else "Audio unmuted.")

    return handle


def make_lock_pc_handler(adapter: OSAdapter) -> Callable[[dict[str, Any]], ToolResult]:
    def handle(args: dict[str, Any]) -> ToolResult:
        if args:
            return ToolResult(False, "Lock does not accept any arguments.")
        try:
            adapter.lock()
        except Exception:
            logger.exception("Could not lock the workstation.")
            return ToolResult(False, "I couldn't lock the PC. Please try again.")
        return ToolResult(True, "Locking the PC.")

    return handle
