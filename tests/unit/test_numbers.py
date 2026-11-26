"""Spoken integers must never silently become different numeric values."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from atlas.nlu.numbers import parse_number


@pytest.mark.parametrize(
    "text,expected",
    [
        ("0", 0),
        ("100", 100),
        ("-10", -10),
        ("+40", 40),
        ("150", 150),
        ("zero", 0),
        ("one", 1),
        ("nineteen", 19),
        ("twenty", 20),
        ("forty", 40),
        ("forty-two", 42),
        ("ninety nine", 99),
        ("one hundred", 100),
        ("one hundred and ten", 110),
        ("two hundred five", 205),
        ("nine hundred ninety nine", 999),
        ("minus ten", -10),
        ("negative forty two", -42),
        (" FIFTY ", 50),
    ],
)
def test_digits_and_spoken_integers(text: str, expected: int) -> None:
    result = parse_number(text)
    assert type(result) is int
    assert result == expected


@pytest.mark.parametrize(
    "text",
    [
        "",
        " ",
        "lots",
        "40.5",
        "4,0",
        "forty seventy",
        "one two",
        "twenty ten",
        "zero hundred",
        "hundred",
        "one hundred and",
        "and forty",
        "ten hundred",
        "one hundred one hundred",
        "--10",
        "minus",
        "- 10",
        "forty percent",
    ],
)
def test_invalid_numbers_are_rejected(text: str) -> None:
    assert parse_number(text) is None


@pytest.mark.parametrize("text", ["-forty", "forty-", "forty--two", "9999999999"])
def test_malformed_signs_and_oversize_integer_are_rejected(text: str) -> None:
    assert parse_number(text) is None


@pytest.mark.parametrize(
    "text,expected", [("twenty one", 21), ("twenty nine", 29), ("999999999", 999999999)]
)
def test_number_grammar_boundaries(text: str, expected: int) -> None:
    assert parse_number(text) == expected


def test_zero_unit_cannot_follow_a_tens_word() -> None:
    assert parse_number("twenty zero") is None


@pytest.mark.parametrize(
    "text,expected", [("two hundred", 200), ("nine hundred", 900), ("minus two hundred", -200)]
)
def test_exact_hundreds(text: str, expected: int) -> None:
    result = parse_number(text)
    assert type(result) is int and result == expected


def test_extra_number_words_are_not_ignored() -> None:
    assert parse_number("twenty one five") is None


@pytest.mark.parametrize("text", ["one apple", "one hamster", "one hundred a five"])
def test_hundred_grammar_requires_exact_words(text: str) -> None:
    assert parse_number(text) is None


@pytest.mark.parametrize(
    "text,expected", [("one hundred forty", 140), ("three hundred and thirty three", 333)]
)
def test_hundreds_and_remainder_are_added(text: str, expected: int) -> None:
    assert parse_number(text) == expected


@given(st.integers(min_value=-100000, max_value=100000))
def test_integer_text_round_trip(value: int) -> None:
    assert parse_number(str(value)) == value
