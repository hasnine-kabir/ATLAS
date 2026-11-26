"""Strict small English integer parser for local system controls."""

from __future__ import annotations

import re

_SMALL = dict(
    zip(
        [
            "zero",
            "one",
            "two",
            "three",
            "four",
            "five",
            "six",
            "seven",
            "eight",
            "nine",
            "ten",
            "eleven",
            "twelve",
            "thirteen",
            "fourteen",
            "fifteen",
            "sixteen",
            "seventeen",
            "eighteen",
            "nineteen",
        ],
        range(20),
        strict=True,
    )
)
_TENS = dict(
    zip(
        ["twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"],
        range(20, 100, 10),
        strict=True,
    )
)


def _under_hundred(words: list[str]) -> int | None:
    if len(words) == 1:
        return _SMALL.get(words[0], _TENS.get(words[0]))
    if len(words) == 2 and words[0] in _TENS and words[1] in _SMALL:
        unit = _SMALL[words[1]]
        if 1 <= unit <= 9:
            return _TENS[words[0]] + unit
    return None


def parse_number(text: str) -> int | None:
    """Parse signed digits or English integers through nine hundred ninety-nine."""
    text = text.strip().lower().replace("−", "-")
    if re.fullmatch(r"[+-]?[0-9]+", text):
        # Avoid pathological integer conversions from an unbounded transcript.
        if len(text.lstrip("+-")) > 9:
            return None
        return int(text)
    if re.search(r"(?<![a-z])-|-(?![a-z])", text):
        return None
    words = text.replace("-", " ").split()
    sign = 1
    if words and words[0] in ("minus", "negative"):
        sign = -1
        words = words[1:]
    if len(words) >= 2 and words[1] == "hundred" and words[0] in _SMALL:
        hundreds = _SMALL[words[0]]
        if not 1 <= hundreds <= 9:
            return None
        rest = words[2:]
        if not rest:
            return sign * hundreds * 100
        if rest[0] == "and":
            rest = rest[1:]
        remainder = _under_hundred(rest)
        return sign * (hundreds * 100 + remainder) if remainder is not None else None
    value = _under_hundred(words)
    return sign * value if value is not None else None
