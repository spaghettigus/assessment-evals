"""Small-sample statistics for comparing evaluation runs before and after a change.

See `spec/stats.md`. Functions return None where the spec says a result is invalid or undefined.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum
from math import sqrt

# The 97.5th percentile of the standard normal: a 95% two-sided interval.
Z = 1.959963984540054

# An interval that ends at zero up to rounding must read the same in every implementation.
_MARGIN = 1e-12


@dataclass(frozen=True, slots=True)
class Interval:
    low: float
    high: float


@dataclass(frozen=True, slots=True)
class Difference:
    difference: float
    low: float
    high: float


@dataclass(frozen=True, slots=True)
class Runs:
    passes: int
    runs: int


class Verdict(StrEnum):
    BETTER = "better"
    WORSE = "worse"
    NO_DIFFERENCE = "no_difference"
    TOO_FEW_RUNS = "too_few_runs"
    INVALID = "invalid"


def wilson(successes: int, trials: int) -> Interval | None:
    """Wilson score interval for a proportion, or None if the counts are not valid."""
    if trials < 1 or successes < 0 or successes > trials:
        return None
    n = trials
    p = successes / n
    z2 = Z * Z
    denominator = 1 + z2 / n
    center = (p + z2 / (2 * n)) / denominator
    half = Z * sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / denominator
    # The endpoints at 0/n and n/n are exact, not whatever rounding leaves behind.
    low = 0.0 if successes == 0 else max(0.0, center - half)
    high = 1.0 if successes == trials else min(1.0, center + half)
    return Interval(low, high)


def newcombe_difference(baseline: Runs, candidate: Runs) -> Difference | None:
    """Newcombe's method 10 interval for `candidate - baseline`, or None if a side is invalid."""
    first = wilson(baseline.passes, baseline.runs)
    second = wilson(candidate.passes, candidate.runs)
    if first is None or second is None:
        return None
    p1 = baseline.passes / baseline.runs
    p2 = candidate.passes / candidate.runs
    d = p2 - p1
    low = d - sqrt((p2 - second.low) ** 2 + (first.high - p1) ** 2)
    high = d + sqrt((second.high - p2) ** 2 + (p1 - first.low) ** 2)
    return Difference(d, low, high)


def compare(baseline: Runs, candidate: Runs, min_runs: int = 5) -> Verdict:
    """Verdict on a candidate against a baseline."""
    diff = newcombe_difference(baseline, candidate)
    if diff is None:
        return Verdict.INVALID
    if diff.low > _MARGIN:
        return Verdict.BETTER
    if diff.high < -_MARGIN:
        return Verdict.WORSE
    # An interval that includes zero says little when either side has only a few runs.
    if baseline.runs < min_runs or candidate.runs < min_runs:
        return Verdict.TOO_FEW_RUNS
    return Verdict.NO_DIFFERENCE


def cohen_kappa(matrix: Sequence[Sequence[int]]) -> float | None:
    """Cohen's kappa for a square table of counts, or None where it is undefined."""
    size = len(matrix)
    if size == 0 or any(len(row) != size for row in matrix):
        return None
    if any(count < 0 for row in matrix for count in row):
        return None
    total = sum(sum(row) for row in matrix)
    if total == 0:
        return None
    row_totals = [sum(row) for row in matrix]
    column_totals = [sum(row[j] for row in matrix) for j in range(size)]
    # Integers throughout, so that "both raters used one category" is detected exactly and the
    # only rounding is the final division.
    chance = sum(r * c for r, c in zip(row_totals, column_totals, strict=True))
    if chance == total * total:
        return None
    diagonal = sum(matrix[i][i] for i in range(size))
    return (diagonal * total - chance) / (total * total - chance)
