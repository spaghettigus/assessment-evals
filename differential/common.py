"""Types and constants shared by the case generators."""

from typing import Any

Json = Any
Input = dict[str, Json]
Item = tuple[str, str, str, Input]  # family, module, op, input

# Letters added after Unicode 15. The spec says implementations may disagree about them, so they
# are never generated at random. compare.py allows a difference on these cases and on no others.
POST15 = [
    0x1C89,
    0xA7CB,
    0xA7CC,
    0xA7DA,
    0xA7DC,
    0x10D4A,
    0x16100,
    0x1E5D0,
    0x11BC0,
    0x105C0,
    0x11380,
    0x16D40,
    0x10940,
    0x11DB0,
    0x16EA0,
    0x1E6C0,
    0x323B0,
    0xA7CE,
    0xA7CF,
    0xA7D2,
    0xA7D4,
    0xA7F1,
    0x10EC2,
]
