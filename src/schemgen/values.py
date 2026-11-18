"""Numbers in a netlist, for example "1kΩ", "23fF", "1Meg", "1e-14".

The netlist keeps every value as text. This module turns the text into a float
when a number is needed.
"""

from __future__ import annotations

import math
import re

# Scale letter -> power of ten. The letters are case-sensitive: "m" is milli.
# Mega is spelled "Meg" and is handled apart, because it also starts with an m.
SCALE_EXPONENTS = {"f": -15, "p": -12, "n": -9, "u": -6, "m": -3, "k": 3}
MEGA_EXPONENT = 6

# A unit may follow the scale: "fF" is femto + farad. A unit does not change the number.
UNITS = ("Ω", "F", "H", "A", "V", "s")

# The digits are ASCII only. "\d" would also match digits of other scripts, such as "٣".
_NUMBER = re.compile(
    r"""
    (?P<mantissa> [+-]? (?: [0-9]+ (?: \.[0-9]* )? | \.[0-9]+ ) )    # 12   12.7   .5   -5
    (?: [eE] (?P<exponent> [+-]? [0-9]+ ) )?                         # e6   e-14
    """,
    re.VERBOSE,
)


def is_expression(text: str) -> bool:
    """True for a brace expression such as "{gain/2}".

    It is one pair of braces around some text. The text has no other brace.
    """
    inside = text[1:-1]
    return bool(inside) and text[0] == "{" and text[-1] == "}" and "{" not in inside and "}" not in inside


def parse_value(text: str) -> float | None:
    """Convert a literal such as "1kΩ" or "23fF" to a float.

    A brace expression gives None: its value depends on the parameters of the cell.
    Any other text raises ValueError. So does a number that is too large for a float, such as "1e999".
    """
    if is_expression(text):
        return None
    match = _NUMBER.match(text)
    if match is None:
        raise ValueError(f"not a value: {text!r}")
    scale, unit = _split_scale(text[match.end() :])
    if unit and unit not in UNITS:
        raise ValueError(f"not a value: {text!r}")
    exponent = int(match["exponent"] or 0) + scale
    # Python reads the scale as a decimal exponent, so "12.7m" is exactly 0.0127.
    number = float(f"{match['mantissa']}e{exponent}")
    if not math.isfinite(number):
        raise ValueError(f"not a value: {text!r}")
    return number


def _split_scale(suffix: str) -> tuple[int, str]:
    """Split the text after the number into (power of ten, unit).

    "Meg" is tested first. A table of single letters alone would read "1Meg" as milli.
    """
    if suffix[:3].lower() == "meg":
        return MEGA_EXPONENT, suffix[3:]
    if suffix[:1] in SCALE_EXPONENTS:
        return SCALE_EXPONENTS[suffix[:1]], suffix[1:]
    return 0, suffix
