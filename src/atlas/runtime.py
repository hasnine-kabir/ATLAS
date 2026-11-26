"""Shared production wiring so every input mode receives the safety gate."""

from __future__ import annotations

import logging
import os
from pathlib import Path
from typing import Any

from atlas.composer import ResponseComposer
from atlas.os_adapter.base import OSAdapter
from atlas.safety.audit import AuditLog
from atlas.safety.confirm import SafetyGate
from atlas.safety.risk import ToolRiskPolicy
from atlas.tools.apps import make_open_app_handler
from atlas.tools.registry import ToolRegistry
from atlas.tools.system import (
    make_level_handler,
    make_lock_pc_handler,
    make_mute_handler,
    make_sleep_pc_handler,
)

logger = logging.getLogger(__name__)


def build_command_runtime(
    config: dict[str, Any],
    adapter: OSAdapter,
) -> tuple[ToolRegistry, SafetyGate]:
    """Register built-ins and open the configured persistent audit database."""
    safety = config.get("safety", {})
    blocked = safety.get("blocked_tools", [])
    if not isinstance(blocked, list) or any(not isinstance(name, str) for name in blocked):
        raise ValueError("safety.blocked_tools must be a list of tool names.")
    timeout = float(config.get("assistant", {}).get("confirm_timeout_s", 8))
    default_path = Path(os.environ.get("APPDATA", str(Path.home()))) / "Atlas" / "audit.db"
    audit = AuditLog(safety.get("audit_log", default_path))
    try:
        gate = SafetyGate(ToolRiskPolicy(blocked_tools=set(blocked)), audit, timeout_s=timeout)
    except Exception:
        audit.close()
        raise
    registry = ToolRegistry()
    registry.register("open_app", make_open_app_handler(adapter))
    registry.register("sleep_pc", make_sleep_pc_handler(adapter))
    registry.register("set_volume", make_level_handler(adapter, "volume"))
    registry.register("change_volume", make_level_handler(adapter, "volume", relative=True))
    registry.register("set_brightness", make_level_handler(adapter, "brightness"))
    registry.register("change_brightness", make_level_handler(adapter, "brightness", relative=True))
    registry.register("mute", make_mute_handler(adapter))
    registry.register("lock_pc", make_lock_pc_handler(adapter))
    return registry, gate


def build_composer(config: dict[str, Any]) -> ResponseComposer:
    """Load voices only when speech is enabled; Piper may be absent."""
    settings = config.get("tts", {})
    if not settings.get("enabled", True):
        return ResponseComposer(None, enabled=False)
    from atlas.tts.fallback import FallbackTTS
    from atlas.tts.sapi import SAPITextToSpeech

    sapi = SAPITextToSpeech(rate=settings.get("rate", 1.0))
    if settings.get("engine", "piper") == "sapi":
        return ResponseComposer(sapi)
    try:
        from atlas.tts.piper import PiperTextToSpeech

        piper = PiperTextToSpeech(
            Path(settings.get("model_path", "models/piper.onnx")),
            Path(settings.get("config_path", "models/piper.json")),
        )
    except Exception as exc:
        logger.warning("Piper unavailable (%s); using Windows SAPI.", exc)
        return ResponseComposer(sapi)
    return ResponseComposer(FallbackTTS(piper, sapi))
