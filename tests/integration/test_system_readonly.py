"""Opt-in real Windows queries; these tests never write settings or lock."""

import os

import pytest

from atlas.os_adapter.windows import WindowsOSAdapter

pytestmark = [
    pytest.mark.windows,
    pytest.mark.skipif(
        os.environ.get("ATLAS_HARDWARE_TESTS") != "1", reason="Opt-in read-only hardware checks"
    ),
]


def test_real_default_endpoint_volume_readonly() -> None:
    level = WindowsOSAdapter().get_volume()
    assert type(level) is int and 0 <= level <= 100


def test_real_first_display_brightness_readonly() -> None:
    try:
        level = WindowsOSAdapter().get_brightness()
    except NotImplementedError:
        pytest.skip("This display does not expose supported brightness control.")
    assert type(level) is int and 0 <= level <= 100
