"""The system fast path preserves signs and rejects malformed commands."""

import pytest

from atlas.nlu.rules import RulesRouter


@pytest.mark.parametrize(
    "utterance,tool,args",
    [
        ("Atlas, volume to forty", "set_volume", {"level": 40}),
        ("set volume to 40%", "set_volume", {"level": 40}),
        ("volume 150", "set_volume", {"level": 150}),
        ("volume to -10", "set_volume", {"level": -10}),
        ("volume to minus ten", "set_volume", {"level": -10}),
        ("volume up", "change_volume", {"delta": 10}),
        ("turn it up", "change_volume", {"delta": 10}),
        ("turn the volume down", "change_volume", {"delta": -10}),
        ("louder", "change_volume", {"delta": 10}),
        ("quieter", "change_volume", {"delta": -10}),
        ("a bit lower", "change_volume", {"delta": -5}),
        ("a bit louder", "change_volume", {"delta": 5}),
        ("mute", "mute", {"muted": True}),
        ("unmute", "mute", {"muted": False}),
        ("mute the volume", "mute", {"muted": True}),
        ("brightness to one hundred and ten", "set_brightness", {"level": 110}),
        ("set brightness to fifty percent", "set_brightness", {"level": 50}),
        ("brightness up", "change_brightness", {"delta": 10}),
        ("brightness down a bit", "change_brightness", {"delta": -5}),
        ("lock the PC", "lock_pc", {}),
        ("lock my computer please", "lock_pc", {}),
    ],
)
def test_system_commands(utterance: str, tool: str, args: dict) -> None:
    intent = RulesRouter({}).route(utterance)
    assert intent is not None
    assert intent.tool == tool and intent.args == args
    assert intent.source == "rule" and intent.confidence == 1.0


@pytest.mark.parametrize(
    "utterance",
    [
        "volume to 40.5",
        "volume forty seventy",
        "volume to lots",
        "volume to 4,0",
        "don't mute",
        "don't lock the pc",
        "explain volume up",
        "brightness down tomorrow",
        "volume",
        "lock",
        "set volume",
        "turn it up and lock the pc",
    ],
)
def test_ambiguous_or_invalid_system_command_does_nothing(utterance: str) -> None:
    assert RulesRouter({}).route(utterance) is None


@pytest.mark.parametrize("control", ["volume", "brightness"])
@pytest.mark.parametrize("number", ["1/2", "4,,0", "40:5", "40٫5", "forty@two"])
def test_numeric_punctuation_is_not_deleted(control: str, number: str) -> None:
    assert RulesRouter({}).route(f"{control} to {number}") is None


def test_unicode_minus_remains_negative() -> None:
    intent = RulesRouter({}).route("volume to −40")
    assert intent is not None and intent.args == {"level": -40}
