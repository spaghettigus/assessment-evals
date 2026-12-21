"""Checks that a quotation is really in a source text and resolves it to an exact span.

Typography differences (curly quotes, dashes, line breaks, zero-width characters) are accepted
and nothing else is. Every offset is a code point index into the original source, with `end`
exclusive. See `spec/grounding.md`.
"""

from __future__ import annotations

import hashlib
import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

_WHITESPACE = frozenset(
    "\t\n\r \u00a0\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u202f\u3000"
)
_DELETED = frozenset("\u200b\u200c\u200d\u2060\ufeff\u00ad")
_SINGLE_QUOTES = frozenset("\u2018\u2019\u201a\u2032")
_DOUBLE_QUOTES = frozenset("\u201c\u201d\u201e\u2033\u00ab\u00bb")
_DASHES = frozenset("\u2010\u2011\u2012\u2013\u2014\u2212")
_BLANK_LINE = re.compile("\n[" + re.escape("".join(_WHITESPACE - {"\n"} | _DELETED)) + "]*\n")


@dataclass(frozen=True, slots=True)
class Match:
    start: int
    end: int
    text: str
    matched_folded: bool


@dataclass(frozen=True, slots=True)
class Verification:
    """The first occurrence of a quote and how many occurrences there are in all."""

    first: Match
    occurrences: int


class DropReason(StrEnum):
    OVER_TARGET_LIMIT = "over_target_limit"
    EMPTY_QUOTE = "empty_quote"
    NOT_FOUND = "not_found"
    BAD_OCCURRENCE = "bad_occurrence"
    AMBIGUOUS = "ambiguous"
    CROSSES_PARAGRAPH = "crosses_paragraph"
    NO_WORDS = "no_words"
    TOO_MANY_WORDS = "too_many_words"
    OVERLAPS_EARLIER = "overlaps_earlier"


@dataclass(frozen=True, slots=True)
class Target:
    quote: str
    occurrence: int | None = None


@dataclass(frozen=True, slots=True)
class ResolveLimits:
    max_words: int = 12
    max_targets: int = 8


@dataclass(frozen=True, slots=True)
class Anchor:
    target: int
    start: int
    end: int
    text: str
    matched_folded: bool


@dataclass(frozen=True, slots=True)
class Dropped:
    target: int
    reason: DropReason


@dataclass(frozen=True, slots=True)
class Resolution:
    """Anchors are only valid for the exact text they were resolved against, so keep the hash."""

    content_hash: str
    anchors: tuple[Anchor, ...]
    dropped: tuple[Dropped, ...]


@dataclass(frozen=True, slots=True)
class _Folded:
    text: str
    # origins[i] is the (start, end) range of original code points that produced text[i].
    origins: tuple[tuple[int, int], ...]


def _fold(text: str) -> _Folded:
    chars: list[str] = []
    origins: list[tuple[int, int]] = []
    run_start = run_end = -1  # the whitespace run being collected, if run_start >= 0

    def close_run() -> None:
        nonlocal run_start
        if run_start >= 0:
            chars.append(" ")
            origins.append((run_start, run_end))
            run_start = -1

    for i, ch in enumerate(text):
        if ch in _WHITESPACE:
            if run_start < 0:
                run_start = i
            run_end = i + 1
        elif ch in _DELETED:
            continue  # a deleted character does not split a whitespace run
        else:
            close_run()
            if ch in _SINGLE_QUOTES:
                folded = "'"
            elif ch in _DOUBLE_QUOTES:
                folded = '"'
            elif ch in _DASHES:
                folded = "-"
            elif ch == "\u2026":
                folded = "..."
            else:
                folded = ch
            for c in folded:
                chars.append(c)
                origins.append((i, i + 1))
    close_run()
    return _Folded("".join(chars), tuple(origins))


def _trim(text: str) -> str:
    start, end = 0, len(text)
    while start < end and text[start] in _WHITESPACE:
        start += 1
    while end > start and text[end - 1] in _WHITESPACE:
        end -= 1
    return text[start:end]


def _is_word(ch: str) -> bool:
    # Marks count so that `cafe` is not found inside `café` written with a combining accent.
    return unicodedata.category(ch)[0] in "LMN"


def _occurrences(haystack: str, needle: str) -> list[int]:
    """Start indices of non-overlapping occurrences, scanning left to right."""
    found: list[int] = []
    pos = haystack.find(needle)
    while pos >= 0:
        found.append(pos)
        pos = haystack.find(needle, pos + len(needle))
    return found


def _on_word_edges(source: str, start: int, end: int) -> bool:
    """Every code point that folding deletes is ignored, inside the span and outside it."""
    first, last = start, end - 1
    while first <= last and source[first] in _DELETED:
        first += 1
    while last >= first and source[last] in _DELETED:
        last -= 1
    if first > last:
        return True
    if _is_word(source[first]):
        before = start - 1
        while before >= 0 and source[before] in _DELETED:
            before -= 1
        if before >= 0 and _is_word(source[before]):
            return False
    if _is_word(source[last]):
        after = end
        while after < len(source) and source[after] in _DELETED:
            after += 1
        if after < len(source) and _is_word(source[after]):
            return False
    return True


def _prepare(quote: str) -> tuple[str, str] | None:
    """The trimmed quote and its folded, trimmed form, or None when either is empty."""
    trimmed = _trim(quote)
    folded = _trim(_fold(trimmed).text)
    return (trimmed, folded) if trimmed and folded else None


def _inside_one_ellipsis(origins: tuple[tuple[int, int], ...], first: int, last: int) -> bool:
    return (first > 0 and origins[first - 1] == origins[first]) or (
        last + 1 < len(origins) and origins[last + 1] == origins[last]
    )


def _require_text(*texts: str) -> None:
    """An unpaired surrogate is not text; strict encoding raises for it."""
    for text in texts:
        text.encode("utf-8")


def _find_matches(source: str, prepared: tuple[str, str]) -> list[Match]:
    trimmed, folded_quote = prepared

    exact = [
        Match(i, i + len(trimmed), trimmed, False)
        for i in _occurrences(source, trimmed)
        if _on_word_edges(source, i, i + len(trimmed))
    ]
    if exact:
        return exact

    folded_source = _fold(source)
    matches: list[Match] = []
    for i in _occurrences(folded_source.text, folded_quote):
        last = i + len(folded_quote) - 1
        if _inside_one_ellipsis(folded_source.origins, i, last):
            continue
        start = folded_source.origins[i][0]
        end = folded_source.origins[last][1]
        if _on_word_edges(source, start, end):
            matches.append(Match(start, end, source[start:end], True))
    return matches


def verify(source: str, quote: str) -> Verification | None:
    """Find `quote` in `source`. Returns None when it does not occur."""
    _require_text(source, quote)
    prepared = _prepare(quote)
    matches = _find_matches(source, prepared) if prepared else []
    return Verification(matches[0], len(matches)) if matches else None


def _word_count(text: str) -> int:
    count = 0
    in_word = False
    for ch in text:
        word = _is_word(ch)
        count += word and not in_word
        in_word = word
    return count


def resolve(
    source: str, targets: Sequence[Target], limits: ResolveLimits | None = None
) -> Resolution:
    """Resolve each target to an anchor or drop it with one reason."""
    limits = limits or ResolveLimits()
    _require_text(source, *(target.quote for target in targets))
    digest = hashlib.sha256(source.encode("utf-8")).hexdigest()
    anchors: list[Anchor] = []
    dropped: list[Dropped] = []
    for index, target in enumerate(targets):
        outcome = _resolve_one(source, index, target, anchors, limits)
        if isinstance(outcome, Anchor):
            anchors.append(outcome)
        else:
            dropped.append(Dropped(index, outcome))
    return Resolution(digest, tuple(anchors), tuple(dropped))


def _resolve_one(
    source: str, index: int, target: Target, accepted: list[Anchor], limits: ResolveLimits
) -> Anchor | DropReason:
    if len(accepted) >= limits.max_targets:
        return DropReason.OVER_TARGET_LIMIT
    prepared = _prepare(target.quote)
    if prepared is None:
        return DropReason.EMPTY_QUOTE
    matches = _find_matches(source, prepared)
    if not matches:
        return DropReason.NOT_FOUND
    if target.occurrence is None:
        if len(matches) > 1:
            return DropReason.AMBIGUOUS
        chosen = matches[0]
    elif 0 <= target.occurrence < len(matches):
        chosen = matches[target.occurrence]
    else:
        return DropReason.BAD_OCCURRENCE
    if _BLANK_LINE.search(chosen.text):
        return DropReason.CROSSES_PARAGRAPH
    words = _word_count(chosen.text)
    if words == 0:
        return DropReason.NO_WORDS
    if words > limits.max_words:
        return DropReason.TOO_MANY_WORDS
    if any(chosen.start < a.end and a.start < chosen.end for a in accepted):
        return DropReason.OVERLAPS_EARLIER
    return Anchor(index, chosen.start, chosen.end, chosen.text, chosen.matched_folded)
