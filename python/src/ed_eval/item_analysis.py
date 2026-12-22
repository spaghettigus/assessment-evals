"""What a class's answers say about each question, and about its answer key.

See `spec/item_analysis.md`. Functions return None where the spec says a result is invalid or
undefined.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from math import sqrt

# One row per student, one column per question: the option each student chose, or None for a skip.
Answers = Sequence[Sequence[int | None]]


@dataclass(frozen=True, slots=True)
class ItemStats:
    difficulty: float
    discrimination: float | None
    better_option: int | None
    """The option that looks more like the right answer than the marked one does, if any."""


def mark(answers: Answers, key: Sequence[int]) -> list[list[int]]:
    """1 for each answer that matches the key and 0 for each that does not, skips included."""
    return [
        [int(chosen == right) for chosen, right in zip(row, key, strict=True)] for row in answers
    ]


def item_analysis(
    answers: Answers, key: Sequence[int], *, corrected: bool = True
) -> list[ItemStats] | None:
    """Difficulty, discrimination and a check on the key, for each question.

    `corrected` leaves a question out of the total that its discrimination is measured against.
    """
    if not _is_table(answers) or len(answers[0]) != len(key):
        return None
    scores = mark(answers, key)
    totals = [sum(row) for row in scores]
    results: list[ItemStats] = []
    for question, right in enumerate(key):
        chosen = [row[question] for row in answers]
        marks = [row[question] for row in scores]
        rest = [total - own for total, own in zip(totals, marks, strict=True)]
        results.append(
            ItemStats(
                difficulty=sum(marks) / len(marks),
                discrimination=_correlation(marks, rest if corrected else totals),
                better_option=_better_option(chosen, right, rest),
            )
        )
    return results


def cronbach_alpha(scores: Sequence[Sequence[int]]) -> float | None:
    """Cronbach's alpha for a table of integer scores, or None where it is undefined."""
    if not _is_table(scores):
        return None
    total = _spread([sum(row) for row in scores])
    if total == 0:
        return None
    k = len(scores[0])
    items = sum(_spread(item) for item in zip(*scores, strict=True))
    return k * (total - items) / ((k - 1) * total)


def _better_option(chosen: Sequence[int | None], key: int, rest: Sequence[int]) -> int | None:
    """An option more students chose than the key, and that fits the stronger ones as well."""

    def fit(option: int) -> float | None:
        return _correlation([int(choice == option) for choice in chosen], rest)

    counts = Counter(choice for choice in chosen if choice is not None)
    # None when nobody chose the key, or when every student did equally well on the rest. There is
    # then nothing to compare, and popularity decides alone.
    key_fit = fit(key)
    better: list[tuple[int, float, int]] = []
    for option, count in counts.items():
        option_fit = fit(option) or 0.0
        if count > counts[key] and (key_fit is None or option_fit >= key_fit):
            better.append((count, option_fit, -option))
    return -max(better)[2] if better else None


def _is_table(rows: Sequence[Sequence[int | None]]) -> bool:
    return len(rows) >= 2 and len(rows[0]) >= 2 and len({len(row) for row in rows}) == 1


def _spread(values: Sequence[int]) -> int:
    """The variance times n squared, which is a whole number."""
    return len(values) * sum(v * v for v in values) - sum(values) ** 2


def _correlation(x: Sequence[int], y: Sequence[int]) -> float | None:
    spread = _spread(x) * _spread(y)
    if spread == 0:
        return None
    shared = len(x) * sum(a * b for a, b in zip(x, y, strict=True)) - sum(x) * sum(y)
    return shared / sqrt(spread)
