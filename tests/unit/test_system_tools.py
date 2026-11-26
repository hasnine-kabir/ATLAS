"""Unit tests for system tools (sleep_pc) (Slice 5)."""

import pytest

from atlas.os_adapter.fake import FakeOSAdapter
from atlas.tools.system import (
    make_level_handler,
    make_lock_pc_handler,
    make_mute_handler,
    make_sleep_pc_handler,
)


@pytest.fixture
def adapter() -> FakeOSAdapter:
    return FakeOSAdapter()


def test_sleep_pc_happy_path(adapter: FakeOSAdapter) -> None:
    handler = make_sleep_pc_handler(adapter)
    result = handler({})

    assert result.ok is True
    assert "sleep" in result.say.lower()
    assert adapter.slept is True


def test_sleep_pc_adapter_error(adapter: FakeOSAdapter) -> None:
    adapter.fail_sleep = True
    handler = make_sleep_pc_handler(adapter)
    result = handler({})

    assert result.ok is False
    assert "failed" in result.say.lower()


def test_sleep_pc_rejects_unexpected_arguments(adapter: FakeOSAdapter) -> None:
    result = make_sleep_pc_handler(adapter)({"force": True})
    assert result.ok is False
    assert adapter.slept is False


@pytest.mark.parametrize("control", ["volume", "brightness"])
@pytest.mark.parametrize(
    "level,expected", [(-10, 0), (0, 0), (1, 1), (40, 40), (99, 99), (100, 100), (150, 100)]
)
def test_set_level_clamps_before_os_call(adapter, control, level, expected) -> None:
    result = make_level_handler(adapter, control)({"level": level})
    assert result.ok and result.data == {"level": expected}
    assert adapter.system_calls == [("set_" + control, expected)]


@pytest.mark.parametrize("control", ["volume", "brightness"])
@pytest.mark.parametrize(
    "current,delta,expected", [(95, 10, 100), (5, -10, 0), (40, 5, 45), (40, -5, 35), (40, 0, 40)]
)
def test_relative_level_reads_current_and_clamps(
    adapter, control, current, delta, expected
) -> None:
    setattr(adapter, control, current)
    result = make_level_handler(adapter, control, relative=True)({"delta": delta})
    assert result.ok and result.data == {"level": expected}
    assert adapter.system_calls == [("get_" + control, None), ("set_" + control, expected)]


@pytest.mark.parametrize(
    "args",
    [
        {},
        {"level": True},
        {"level": 4.5},
        {"level": "40"},
        {"level": None},
        {"level": 40, "force": True},
    ],
)
def test_invalid_level_args_never_touch_os(adapter, args) -> None:
    assert not make_level_handler(adapter, "volume")(args).ok
    assert not adapter.system_calls


@pytest.mark.parametrize(
    "control,relative,operation",
    [
        ("volume", False, "set_volume"),
        ("volume", True, "get_volume"),
        ("brightness", False, "set_brightness"),
        ("brightness", True, "get_brightness"),
    ],
)
def test_level_failure_is_clear(adapter, control, relative, operation) -> None:
    adapter.fail_system.add(operation)
    args = {"delta": 10} if relative else {"level": 40}
    assert not make_level_handler(adapter, control, relative=relative)(args).ok


def test_unsupported_brightness_gives_explanation(adapter) -> None:
    adapter.brightness_supported = False
    result = make_level_handler(adapter, "brightness")({"level": 40})
    assert not result.ok and "not supported" in result.say.lower()


@pytest.mark.parametrize("muted", [True, False])
def test_mute_and_unmute(adapter, muted) -> None:
    result = make_mute_handler(adapter)({"muted": muted})
    assert result.ok and adapter.muted is muted
    assert adapter.system_calls == [("set_muted", muted)]
    if muted:
        assert "muted" in result.say.lower() and "unmuted" not in result.say.lower()
    else:
        assert "unmuted" in result.say.lower()


@pytest.mark.parametrize(
    "args", [{}, {"muted": 1}, {"muted": "false"}, {"muted": False, "extra": True}]
)
def test_invalid_mute_args_do_nothing(adapter, args) -> None:
    assert not make_mute_handler(adapter)(args).ok
    assert not adapter.system_calls


def test_lock_and_failure(adapter) -> None:
    assert make_lock_pc_handler(adapter)({}).ok
    assert adapter.locked
    adapter.fail_system.add("lock")
    assert not make_lock_pc_handler(adapter)({}).ok


def test_lock_rejects_extra_args(adapter) -> None:
    assert not make_lock_pc_handler(adapter)({"force": True}).ok
    assert not adapter.locked


def test_mute_failure(adapter) -> None:
    adapter.fail_system.add("set_muted")
    assert not make_mute_handler(adapter)({"muted": True}).ok


@pytest.mark.parametrize("relative,expected", [(False, 10), (True, 35)])
def test_control_selection_uses_value_not_string_identity(adapter, relative, expected) -> None:
    adapter.volume, adapter.brightness = 25, 75
    control = "".join(["vol", "ume"])
    args = {"delta": 10} if relative else {"level": 10}
    result = make_level_handler(adapter, control, relative=relative)(args)
    assert result.ok and adapter.volume == expected
    assert adapter.brightness == 75
