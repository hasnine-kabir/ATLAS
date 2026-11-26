"""Deterministic volume, brightness, mute and lock rules."""

from __future__ import annotations

import re

from atlas.nlu.contracts import Intent
from atlas.nlu.normalize import normalize_text
from atlas.nlu.numbers import parse_number


def route_system(utterance: str) -> Intent | None:
    text = normalize_text(utterance.strip().rstrip(".!?"), preserve_numbers=True)
    if re.fullmatch(r"lock (?:the |my )?(?:pc|computer|workstation)", text):
        return Intent("lock_pc", {}, "rule")
    if re.fullmatch(r"(?:unmute|mute)(?: (?:the )?(?:volume|sound|audio))?", text):
        return Intent("mute", {"muted": text.startswith("mute")}, "rule")

    for control in ("volume", "brightness"):
        relative = re.fullmatch(
            rf"(?:turn (?:the )?)?{control} (up|down)( a bit)?",
            text,
        )
        if relative:
            step = 5 if relative.group(2) else 10
            delta = step if relative.group(1) == "up" else -step
            return Intent(f"change_{control}", {"delta": delta}, "rule")
        match = re.fullmatch(rf"(?:set (?:the )?)?{control}(?: to)? (.+?)(?: ?%| percent)?", text)
        if match:
            value = parse_number(match.group(1))
            if value is not None:
                return Intent(f"set_{control}", {"level": value}, "rule")

    relative = re.fullmatch(r"(?:turn it (up|down)|(a bit )?(louder|quieter|lower))", text)
    if relative:
        step = 5 if relative.group(2) else 10
        direction = relative.group(1) or relative.group(3)
        return Intent(
            "change_volume", {"delta": step if direction in ("up", "louder") else -step}, "rule"
        )
    return None
