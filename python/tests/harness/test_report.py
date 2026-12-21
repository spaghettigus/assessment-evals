"""The report is the product: its numbers, its wording and its alignment."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ed_eval import stats
from ed_eval.harness import (
    Attempt,
    FailureClass,
    Note,
    Observation,
    Run,
    SoftOutcome,
    outcome_of,
    percent,
    percentile,
    render,
    table,
)

ENV, PIPELINE = FailureClass.ENVIRONMENT, FailureClass.PIPELINE


class TestPercentile:
    def test_nearest_rank_examples(self) -> None:
        values = [15, 20, 35, 40, 50]
        assert percentile(values, 0.05) == 15
        assert percentile(values, 0.30) == 20
        assert percentile(values, 0.40) == 20
        assert percentile(values, 0.50) == 35
        assert percentile(values, 1.0) == 50

    def test_the_median_of_an_even_count_is_the_lower_middle_value(self) -> None:
        assert percentile([1, 2, 3, 4], 0.5) == 2

    def test_the_input_order_does_not_matter(self) -> None:
        assert percentile([50, 15, 40, 20, 35], 0.5) == 35

    def test_a_rank_that_is_a_whole_number_in_decimal_but_not_in_binary(self) -> None:
        # 0.07 * 100 is 7.000000000000001 in floating point, and the rank is 7, not 8.
        assert percentile(list(range(1, 101)), 0.07) == 7
        assert percentile(list(range(1, 101)), 0.95) == 95
        assert percentile(list(range(1, 101)), 0.99) == 99

    def test_zero_gives_the_smallest(self) -> None:
        assert percentile([3, 1, 2], 0.0) == 1

    def test_one_value(self) -> None:
        assert percentile([7.5], 0.99) == 7.5

    def test_the_input_is_not_sorted_in_place(self) -> None:
        values = [3, 1, 2]
        percentile(values, 0.5)
        assert values == [3, 1, 2]

    def test_no_values_or_a_bad_q_raises(self) -> None:
        with pytest.raises(ValueError):
            percentile([], 0.5)
        for q in (-0.1, 1.1):
            with pytest.raises(ValueError):
                percentile([1], q)


@given(st.lists(st.floats(0, 1000), min_size=1, max_size=50), st.floats(0, 1))
def test_a_percentile_is_always_an_observed_value(values: list[float], q: float) -> None:
    assert percentile(values, q) in values


@given(st.lists(st.floats(0, 1000), min_size=1, max_size=50), st.floats(0, 1), st.floats(0, 1))
def test_a_higher_q_never_gives_a_lower_value(values: list[float], q1: float, q2: float) -> None:
    low, high = sorted((q1, q2))
    assert percentile(values, low) <= percentile(values, high)


class TestTable:
    def test_columns_line_up_as_plain_text(self) -> None:
        text = table(["Name", "Count"], [["alpha", "3"], ["b", "12"]], "lr")
        assert text == (
            "| Name  | Count |\n| :---- | ----: |\n| alpha |     3 |\n| b     |    12 |"
        )

    def test_every_line_has_the_same_width(self) -> None:
        text = table(["A", "Longer header"], [["x", "1"], ["a longer cell", "22"]], "lr")
        assert len({len(line) for line in text.splitlines()}) == 1

    def test_narrow_columns_are_widened_to_a_valid_separator(self) -> None:
        assert table(["N"], [["1"]], "r") == "|   N |\n| --: |\n|   1 |"

    def test_no_rows(self) -> None:
        assert table(["A", "B"], [], "ll").splitlines() == ["| A   | B   |", "| :-- | :-- |"]

    def test_a_row_or_alignment_of_the_wrong_length_raises(self) -> None:
        with pytest.raises(ValueError):
            table(["A", "B"], [["only one"]], "ll")
        with pytest.raises(ValueError):
            table(["A", "B"], [], "l")


@given(
    st.lists(st.lists(st.text(alphabet="abc 123", max_size=8), min_size=3, max_size=3), max_size=6),
    st.text(alphabet="lr", min_size=3, max_size=3),
)
def test_a_table_is_always_rectangular(rows: list[list[str]], align: str) -> None:
    text = table(["x", "y", "z"], rows, align)
    assert len({len(line) for line in text.splitlines()}) == 1


def test_percent() -> None:
    assert percent(None) == "n/a"
    assert percent(0.0) == "0%"
    assert percent(0.875) == "88%"
    assert percent(1.0) == "100%"


def attempt(
    scenario: str,
    repeat: int,
    number: int = 1,
    failure: FailureClass | None = None,
    elapsed: float = 1.0,
    detail: str = "",
) -> Attempt:
    return Attempt(scenario, repeat, number, elapsed, outcome_of(failure), failure, detail)


def observation(
    scenario: str, repeat: int, attempt_number: int, name: str, outcome: SoftOutcome
) -> Observation:
    return Observation(scenario, repeat, attempt_number, Note(name, outcome))


def make_run(
    scenarios: tuple[str, ...],
    attempts: list[Attempt],
    observations: list[Observation] | None = None,
) -> Run:
    return Run(scenarios, tuple(attempts), tuple(observations or ()))


GOLDEN = make_run(
    ("quiz", "quote"),
    [
        attempt("quiz", 1, elapsed=1.0),
        attempt("quiz", 2, 1, ENV, 2.0, "TimeoutError: slow"),
        attempt("quiz", 2, 2, None, 3.0),
        attempt("quiz", 3, 1, PIPELINE, 4.0, "AssertionError: wrong key"),
        attempt("quote", 1, 1, ENV, 5.0, "TimeoutError: slow"),
        attempt("quote", 1, 2, ENV, 6.0, "TimeoutError: slow"),
        attempt("quote", 2, 1, None, 7.0),
    ],
    [
        observation("quiz", 1, 1, "judge", SoftOutcome.MET),
        observation("quiz", 2, 1, "judge", SoftOutcome.MISSED),
        observation("quiz", 2, 2, "judge", SoftOutcome.MET),
        observation("quiz", 3, 1, "judge", SoftOutcome.SKIPPED),
    ],
)

GOLDEN_TEXT = """\
# Evaluation report

## Verdict

**not_a_gate**. This run has not shown that a release is safe, for these reasons:

- scenario 'quiz': 1 of 3 repeats failed
- scenario 'quote': 1 of 2 repeats inconclusive

## Scenarios

| Scenario | Passes | Rate | 95% interval | Inconclusive |
| :------- | -----: | ---: | -----------: | -----------: |
| quiz     |    2/3 |  67% |   21% to 94% |            0 |
| quote    |    1/1 | 100% |  21% to 100% |            1 |

## Soft checks

| Check | Met | Missed | Skipped | Miss rate |
| :---- | --: | -----: | ------: | --------: |
| judge |   2 |      0 |       1 |        0% |

## Failures by class

| Class       | Attempts | Next step                                     |
| :---------- | -------: | :-------------------------------------------- |
| environment |        3 | Run it again                                  |
| throttled   |        0 | Run it again later                            |
| decoder     |        0 | Look at output limits and the response format |
| pipeline    |        1 | Read the failure                              |

- `quiz`, repeat 2, attempt 1: TimeoutError: slow. It was retried.
- `quiz`, repeat 3, attempt 1: AssertionError: wrong key.
- `quote`, repeat 1, attempt 1: TimeoutError: slow. It was retried.
- `quote`, repeat 1, attempt 2: TimeoutError: slow.

## Elapsed time

Seconds per attempt, over 7 attempts.

| Statistic       | Seconds |
| :-------------- | ------: |
| Median          |   4.000 |
| 95th percentile |   7.000 |
| 99th percentile |   7.000 |
| Maximum         |   7.000 |
"""


def test_a_whole_report_is_exactly_this_text() -> None:
    assert render(GOLDEN) == GOLDEN_TEXT


def test_the_same_input_gives_the_same_text() -> None:
    assert render(GOLDEN) == render(GOLDEN)


class TestVerdictSection:
    def test_a_gate_says_why(self) -> None:
        text = render(make_run(("a",), [attempt("a", 1), attempt("a", 2)]))
        assert (
            "**gate**. Every scenario ran, none failed, none was inconclusive, and one passed."
            in text
        )
        assert "\n- " not in text.split("## Scenarios")[0]

    def test_a_run_with_nothing_but_inconclusive_repeats_says_so(self) -> None:
        run = make_run(("a", "b", "c"), [attempt(n, 1, 1, ENV) for n in "abc"])
        top = render(run).split("## Scenarios")[0]
        assert "**not_a_gate**" in top
        assert top.count("inconclusive") == 3
        assert "no repeat passed" in top


class TestStoppedRun:
    def test_the_verdict_section_says_the_run_was_stopped_early(self) -> None:
        run = Run(("a",), (attempt("a", 1),), (), stopped_early=True)
        top = render(run).split("## Scenarios")[0]
        assert "**not_a_gate**" in top
        assert "- the run was stopped early, so repeats are missing" in top

    def test_a_run_that_was_not_stopped_does_not_mention_it(self) -> None:
        assert "stopped early" not in render(make_run(("a",), [attempt("a", 1)]))


class TestScenarioSection:
    def test_inconclusive_repeats_are_shown_and_are_not_in_the_rate(self) -> None:
        run = make_run(
            ("a",), [attempt("a", 1), attempt("a", 2, 1, ENV), attempt("a", 3, 1, PIPELINE)]
        )
        row = next(line for line in render(run).splitlines() if line.startswith("| a "))
        assert "1/2" in row
        assert "50%" in row
        assert row.rstrip(" |").endswith("1")

    def test_the_interval_is_the_wilson_interval(self) -> None:
        run = make_run(
            ("a",), [attempt("a", i) for i in range(1, 6)] + [attempt("a", 6, 1, PIPELINE)]
        )
        interval = stats.wilson(5, 6)
        assert interval is not None
        assert f"{percent(interval.low)} to {percent(interval.high)}" in render(run)

    def test_no_conclusive_repeat_has_no_rate(self) -> None:
        run = make_run(("a",), [attempt("a", 1, 1, ENV), attempt("a", 1, 2, ENV)])
        row = next(line for line in render(run).splitlines() if line.startswith("| a "))
        assert "0/0" in row
        assert row.count("n/a") == 2

    @pytest.mark.parametrize(
        ("before", "after", "expected"),
        [
            ((2, 20), (20, 20), "better"),
            ((20, 20), (2, 20), "worse"),
            ((10, 20), (11, 20), "no_difference"),
            ((3, 3), (3, 3), "too_few_runs"),
        ],
    )
    def test_a_baseline_adds_the_verdict_of_compare(
        self, before: tuple[int, int], after: tuple[int, int], expected: str
    ) -> None:
        def outcomes(passes: int, runs: int) -> Run:
            return make_run(
                ("a",),
                [attempt("a", i, 1, None if i <= passes else PIPELINE) for i in range(1, runs + 1)],
            )

        text = render(outcomes(*after), baseline=outcomes(*before))
        assert "Against baseline" in text
        assert expected == stats.compare(stats.Runs(*before), stats.Runs(*after)).value
        row = next(line for line in text.splitlines() if line.startswith("| a "))
        assert row.rstrip(" |").endswith(expected)

    def test_the_baseline_is_compared_on_conclusive_repeats_only(self) -> None:
        baseline = make_run(
            ("a",), [attempt("a", i, 1, ENV) for i in range(1, 30)] + [attempt("a", 30)]
        )
        run = make_run(("a",), [attempt("a", 1)])
        row = next(line for line in render(run, baseline).splitlines() if line.startswith("| a "))
        assert row.rstrip(" |").endswith("too_few_runs")

    def test_a_scenario_missing_from_the_baseline_says_so(self) -> None:
        run = make_run(("a", "new"), [attempt("a", 1), attempt("new", 1)])
        text = render(run, baseline=make_run(("a",), [attempt("a", 1)]))
        assert "not in baseline" in text

    def test_a_scenario_that_ran_but_was_not_expected_has_a_row(self) -> None:
        run = make_run(("a",), [attempt("a", 1), attempt("typo", 1, 1, PIPELINE)])
        rows = [line for line in render(run).splitlines() if line.startswith("| typo ")]
        assert len(rows) == 1
        assert "0/1" in rows[0]

    def test_the_baseline_passes_are_shown_beside_the_verdict(self) -> None:
        baseline = make_run(
            ("a",), [attempt("a", i, 1, None if i <= 7 else PIPELINE) for i in range(1, 11)]
        )
        run = make_run(("a",), [attempt("a", i) for i in range(1, 11)])
        text = render(run, baseline)
        assert "Baseline passes" in text
        row = next(line for line in text.splitlines() if line.startswith("| a "))
        assert " 7/10 " in row

    def test_there_is_no_baseline_column_without_a_baseline(self) -> None:
        assert "Against baseline" not in render(GOLDEN)


class TestSoftSection:
    def test_only_the_attempt_that_decided_a_repeat_is_counted(self) -> None:
        run = make_run(
            ("a",),
            [attempt("a", 1, 1, ENV), attempt("a", 1, 2)],
            [
                observation("a", 1, 1, "judge", SoftOutcome.MISSED),
                observation("a", 1, 2, "judge", SoftOutcome.MET),
            ],
        )
        assert "| judge |   1 |      0 |       0 |        0% |" in render(run)

    def test_an_all_skipped_check_has_no_miss_rate(self) -> None:
        run = make_run(
            ("a",), [attempt("a", 1)], [observation("a", 1, 1, "judge", SoftOutcome.SKIPPED)]
        )
        row = next(line for line in render(run).splitlines() if line.startswith("| judge"))
        assert row == "| judge |   0 |      0 |       1 |       n/a |"

    def test_no_soft_checks(self) -> None:
        assert "No soft check was recorded." in render(make_run(("a",), [attempt("a", 1)]))


class TestFailureSection:
    def test_every_class_has_a_row_even_at_zero(self) -> None:
        text = render(make_run(("a",), [attempt("a", 1)]))
        for name in ("environment", "throttled", "decoder", "pipeline"):
            assert f"| {name}" in text
        assert "\n- `" not in text

    def test_a_retried_attempt_is_marked(self) -> None:
        run = make_run(
            ("a",), [attempt("a", 1, 1, ENV, detail="TimeoutError: x"), attempt("a", 1, 2)]
        )
        assert "- `a`, repeat 1, attempt 1: TimeoutError: x. It was retried." in render(run)


class TestElapsedSection:
    def test_statistics_are_observed_values(self) -> None:
        run = make_run(("a",), [attempt("a", i, elapsed=float(i)) for i in range(1, 101)])
        text = render(run)
        assert "over 100 attempts" in text
        for label, value in (
            ("Median", "50.000"),
            ("95th percentile", "95.000"),
            ("99th percentile", "99.000"),
            ("Maximum", "100.000"),
        ):
            assert f"| {label}" in text
            assert value in text

    def test_no_attempts(self) -> None:
        text = render(make_run(("a",), []))
        assert "No attempt was made." in text
        assert "**not_a_gate**" in text


@given(st.lists(st.sampled_from([None, ENV, PIPELINE]), min_size=1, max_size=12))
def test_a_report_is_always_a_whole_markdown_document(failures: list[FailureClass | None]) -> None:
    attempts = [attempt("a", i, 1, f) for i, f in enumerate(failures, start=1)]
    text = render(make_run(("a",), attempts))
    assert text.startswith("# Evaluation report\n")
    assert text.endswith("\n")
    assert not text.endswith("\n\n")
    assert text == render(make_run(("a",), attempts))
