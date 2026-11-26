"""Unit tests for tool risk classification and safety policies (Slice 5)."""

import pytest

from atlas.contracts import Risk
from atlas.safety.risk import ToolRiskPolicy, get_default_risk


def test_default_tool_risks() -> None:
    """Verify built-in risk levels for known tools."""
    assert get_default_risk("open_app") == Risk.SAFE
    assert get_default_risk("sleep_pc") == Risk.CONFIRM
    assert get_default_risk("close_window") == Risk.CONFIRM
    assert get_default_risk("delete_file") == Risk.CONFIRM


def test_default_blocked_tools() -> None:
    """Verify hazardous system tools are BLOCKED by default."""
    blocked = ["shell", "registry", "install", "payments"]
    for tool in blocked:
        assert get_default_risk(tool) == Risk.BLOCKED


def test_policy_with_custom_blocked_tools() -> None:
    """Policy honors custom blocked tool set."""
    policy = ToolRiskPolicy(blocked_tools={"open_app", "custom_cmd"})
    assert policy.get_risk("open_app") == Risk.BLOCKED
    assert policy.get_risk("custom_cmd") == Risk.BLOCKED
    assert policy.get_risk("sleep_pc") == Risk.CONFIRM


def test_policy_with_overrides() -> None:
    """Policy allows explicitly overriding risk levels."""
    policy = ToolRiskPolicy(overrides={"custom_safe": Risk.SAFE, "open_app": Risk.CONFIRM})
    assert policy.get_risk("custom_safe") == Risk.SAFE
    assert policy.get_risk("open_app") == Risk.CONFIRM


def test_policy_unknown_tool_defaults_to_confirm() -> None:
    """Unrecognized tools default to CONFIRM for safety."""
    policy = ToolRiskPolicy()
    assert policy.get_risk("mysterious_new_action") == Risk.CONFIRM


@pytest.mark.parametrize("tool,risk", [("shell", Risk.BLOCKED), ("sleep_pc", Risk.CONFIRM)])
def test_builtin_risk_cannot_be_lowered(tool: str, risk: Risk) -> None:
    policy = ToolRiskPolicy(blocked_tools=set(), overrides={tool: Risk.SAFE})
    assert policy.get_risk(tool) == risk


def test_repeating_builtin_block_cannot_allow_an_override() -> None:
    policy = ToolRiskPolicy(blocked_tools={"shell"}, overrides={"shell": Risk.SAFE})
    assert policy.get_risk("shell") == Risk.BLOCKED
