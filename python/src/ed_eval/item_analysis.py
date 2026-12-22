"""What the scores say about each question once students have answered it.

See `spec/item_analysis.md`. Functions return None where the spec says a result is invalid or
undefined.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from math import sqrt

# One row per student, one column per question.
Scores = Sequence[Sequence[int]]


@dataclass(frozen=True, slots=True)
class ItemStats:
    difficulty: float
    discrimination: float | None

    @property
    def check_key(self) -> bool:
        """Whether someone should read this question and its answer key again."""
        return self.discrimination is not None and self.discrimination < 0


def item_analysis(scores: Scores, *, corrected: bool = True) -> list[ItemStats] | None:
    """Difficulty and discrimination for each question, from scores of 0 and 1.

    `corrected` leaves a question out of the total it is compared with.
    """
    if not _is_table(scores) or any(score not in (0, 1) for row in scores for score in row):
        return None
    totals = [sum(row) for row in scores]
    results: list[ItemStats] = []
    for item in zip(*scores, strict=True):
        others = [t - s for t, s in zip(totals, item, strict=True)] if corrected else totals
        results.append(ItemStats(sum(item) / len(item), _correlation(item, others)))
    return results


def cronbach_alpha(scores: Scores) -> float | None:
    """Cronbach's alpha for a table of integer scores, or None where it is undefined."""
    if not _is_table(scores):
        return None
    total = _spread([sum(row) for row in scores])
    if total == 0:
        return None
    k = len(scores[0])
    items = sum(_spread(item) for item in zip(*scores, strict=True))
    return k * (total - items) / ((k - 1) * total)


def _is_table(scores: Scores) -> bool:
    return len(scores) >= 2 and len(scores[0]) >= 2 and len({len(row) for row in scores}) == 1


def _spread(values: Sequence[int]) -> int:
    """The variance times n squared, which is a whole number."""
    return len(values) * sum(v * v for v in values) - sum(values) ** 2


def _correlation(x: Sequence[int], y: Sequence[int]) -> float | None:
    spread = _spread(x) * _spread(y)
    if spread == 0:
        return None
    shared = len(x) * sum(a * b for a, b in zip(x, y, strict=True)) - sum(x) * sum(y)
    return shared / sqrt(spread)
