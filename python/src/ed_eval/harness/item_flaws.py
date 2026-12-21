"""Structural flaws in a multiple-choice item that let a reader guess the answer or make it unfair.

The rules come from published item-writing guidance (Haladyna et al., 2002). `lint` reports
and never blocks: the caller decides what a flaw costs. See `spec/harness.md`, section `item_flaws`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum

_CATCH_ALL = frozenset({"all of the above", "none of the above", "all of these", "none of these"})
_NEGATIVE_WORD = re.compile(r"(?<!\w)(?:not|except)(?!\w)", re.IGNORECASE)
_PLACEHOLDER = re.compile(r"\{\{[^{}]*\}\}")


class FlawKind(StrEnum):
    MALFORMED = "malformed"
    DUPLICATE_OPTION = "duplicate_option"
    LENGTH_CUE = "length_cue"
    CATCH_ALL_OPTION = "catch_all_option"
    NEGATIVE_STEM = "negative_stem"
    TEMPLATE_LEAK = "template_leak"


@dataclass(frozen=True, slots=True)
class Item:
    """`key` lists the indices of the correct options."""

    id: str
    stem: str
    options: tuple[str, ...]
    key: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class Flaw:
    kind: FlawKind
    note: str


def lint(item: Item, ratio: float = 1.5, min_gap: int = 10) -> list[Flaw]:
    """Every flaw that applies, in the order of `FlawKind`. A malformed item is reported alone.

    `ratio` and `min_gap` tune `length_cue`. Both conditions are needed: a ratio alone flags
    `Yes` against `No`, and a gap alone flags an item whose options are all long.
    """
    if ratio <= 0 or min_gap < 0:
        raise ValueError("ratio must be positive and min_gap must not be negative")
    problem = _malformation(item)
    if problem:
        return [Flaw(FlawKind.MALFORMED, problem)]

    flaws: list[Flaw] = []
    first_seen: dict[str, int] = {}
    repeats: list[int] = []
    for index, option in enumerate(item.options):
        folded = option.strip().lower()
        if folded in first_seen:
            repeats.append(index)
        first_seen.setdefault(folded, index)
    if repeats:
        listed = ", ".join(str(i) for i in repeats)
        flaws.append(Flaw(FlawKind.DUPLICATE_OPTION, f"option {listed} repeats an earlier option"))

    correct = sorted(set(item.key))
    others = [o.strip() for i, o in enumerate(item.options) if i not in correct]
    if len(correct) == 1 and len(others) >= 2:
        length = len(item.options[correct[0]].strip())
        mean = sum(len(o) for o in others) / len(others)
        if length > ratio * mean and length - mean > min_gap:
            flaws.append(
                Flaw(
                    FlawKind.LENGTH_CUE,
                    f"the correct option has {length} characters; the others average {mean:.1f}",
                )
            )

    catch_alls = [i for i, o in enumerate(item.options) if _is_catch_all(o)]
    if catch_alls:
        flaws.append(Flaw(FlawKind.CATCH_ALL_OPTION, f"option {catch_alls[0]} is a catch-all"))

    # "NOT" in capitals is the accepted way to write a negative stem. Only a stem that hides
    # the word in lower case is flagged.
    if any(m.group() != m.group().upper() for m in _NEGATIVE_WORD.finditer(item.stem)):
        flaws.append(Flaw(FlawKind.NEGATIVE_STEM, "the stem is negative and does not use capitals"))

    if any(_PLACEHOLDER.search(text) for text in (item.stem, *item.options)):
        flaws.append(Flaw(FlawKind.TEMPLATE_LEAK, "a {{placeholder}} was never filled in"))
    return flaws


def _malformation(item: Item) -> str:
    if len(item.options) < 2:
        return "the item has fewer than two options"
    if any(not option.strip() for option in item.options):
        return "an option is empty"
    if not item.key:
        return "the key is empty"
    if any(not 0 <= index < len(item.options) for index in item.key):
        return "a key index is outside the options"
    return ""


def _is_catch_all(option: str) -> bool:
    text = option.strip().lower()
    return text.removesuffix(".") in _CATCH_ALL
