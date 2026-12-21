"""How often each comparison rule calls a change that did nothing.

The repository README quotes these figures. They are computed here by
enumerating every outcome of the baseline and candidate runs, weighted by its
binomial probability, with the same true pass rate on both sides.

The old rule is kept in this file and nowhere else. It compared the
candidate's observed rate with the baseline's Wilson interval, as though the
candidate's rate were exact. The new rule is `stats.compare`.
"""

from __future__ import annotations

from math import comb

import pytest

from ed_eval.stats import Runs, Verdict, compare, wilson

TRUE_RATE = 0.9


def _probability(passes: int, runs: int, rate: float) -> float:
    return comb(runs, passes) * rate**passes * (1 - rate) ** (runs - passes)


def _old_rule(baseline: Runs, candidate: Runs) -> Verdict:
    interval = wilson(baseline.passes, baseline.runs)
    assert interval is not None
    rate = candidate.passes / candidate.runs
    if rate > interval.high:
        return Verdict.BETTER
    if rate < interval.low:
        return Verdict.WORSE
    return Verdict.NO_DIFFERENCE


def _flag_rates(
    baseline_runs: int,
    candidate_runs: int,
    baseline_rate: float,
    candidate_rate: float,
    *,
    old: bool,
) -> dict[Verdict, float]:
    """The probability of each verdict when the two sides have the given true rates."""
    totals = dict.fromkeys(Verdict, 0.0)
    for baseline_passes in range(baseline_runs + 1):
        for candidate_passes in range(candidate_runs + 1):
            baseline = Runs(baseline_passes, baseline_runs)
            candidate = Runs(candidate_passes, candidate_runs)
            verdict = _old_rule(baseline, candidate) if old else compare(baseline, candidate)
            totals[verdict] += _probability(
                baseline_passes, baseline_runs, baseline_rate
            ) * _probability(candidate_passes, candidate_runs, candidate_rate)
    return totals


# (baseline runs, candidate runs): old better, old worse, new better, new worse, in percent.
README_TABLE = {
    (3, 3): (19.8, 2.1, 0.1, 0.1),
    (10, 10): (25.5, 2.5, 0.5, 0.5),
    (20, 3): (64.0, 19.2, 0.0, 5.4),
    (20, 5): (51.9, 11.2, 0.0, 3.6),
}


@pytest.mark.parametrize(("runs", "expected"), README_TABLE.items())
def test_readme_table(runs: tuple[int, int], expected: tuple[float, float, float, float]) -> None:
    old = _flag_rates(*runs, TRUE_RATE, TRUE_RATE, old=True)
    new = _flag_rates(*runs, TRUE_RATE, TRUE_RATE, old=False)
    actual = (old[Verdict.BETTER], old[Verdict.WORSE], new[Verdict.BETTER], new[Verdict.WORSE])
    assert [round(100 * value, 1) for value in actual] == list(expected)


def test_probabilities_sum_to_one() -> None:
    for old in (True, False):
        assert sum(_flag_rates(20, 5, TRUE_RATE, TRUE_RATE, old=old).values()) == pytest.approx(1.0)


def test_new_rule_flags_an_unchanged_pipeline_under_six_percent() -> None:
    """Across the table, an unchanged pipeline is called better or worse under 6% of the time."""
    for runs in README_TABLE:
        new = _flag_rates(*runs, TRUE_RATE, TRUE_RATE, old=False)
        assert new[Verdict.BETTER] + new[Verdict.WORSE] < 0.06


def test_three_runs_a_side_rarely_detects_a_real_drop() -> None:
    """The cost of the new rule: at 3 against 3 a fall from 90% to 50% is seen 9% of the time."""
    new = _flag_rates(3, 3, 0.9, 0.5, old=False)
    assert round(100 * new[Verdict.WORSE], 1) == 9.1
    assert new[Verdict.TOO_FEW_RUNS] > 0.9
