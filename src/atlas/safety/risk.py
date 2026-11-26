"""Tool risk classification and safety policies for ATLAS."""

from __future__ import annotations

from atlas.contracts import Risk

DEFAULT_BLOCKED: set[str] = {
    "shell",
    "registry",
    "install",
    "payments",
}

DEFAULT_RISKS: dict[str, Risk] = {
    "open_app": Risk.SAFE,
    "set_volume": Risk.SAFE,
    "change_volume": Risk.SAFE,
    "set_brightness": Risk.SAFE,
    "change_brightness": Risk.SAFE,
    "mute": Risk.SAFE,
    "lock_pc": Risk.SAFE,
    "sleep_pc": Risk.CONFIRM,
    "close_window": Risk.CONFIRM,
    "delete_file": Risk.CONFIRM,
}


def get_default_risk(tool_name: str) -> Risk:
    """Return default risk level for a tool."""
    if tool_name in DEFAULT_BLOCKED:
        return Risk.BLOCKED
    return DEFAULT_RISKS.get(tool_name, Risk.CONFIRM)


class ToolRiskPolicy:
    """Configurable policy determining the risk level for any tool call."""

    def __init__(
        self,
        blocked_tools: set[str] | None = None,
        overrides: dict[str, Risk] | None = None,
    ) -> None:
        self._blocked_tools = DEFAULT_BLOCKED | set(blocked_tools or ())
        self._overrides = dict(overrides) if overrides is not None else {}

    def get_risk(self, tool_name: str) -> Risk:
        """Resolve the risk level for *tool_name* based on policy configuration."""
        if tool_name in self._blocked_tools:
            return Risk.BLOCKED
        if tool_name in self._overrides:
            override = self._overrides[tool_name]
            if tool_name in DEFAULT_RISKS and DEFAULT_RISKS[tool_name] == Risk.CONFIRM:
                return Risk.BLOCKED if override == Risk.BLOCKED else Risk.CONFIRM
            return override
        return get_default_risk(tool_name)
