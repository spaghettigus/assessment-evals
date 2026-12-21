"""Failure classes, repeat outcomes, the verdict and the stopping rule."""

from __future__ import annotations

import json

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ed_eval.harness import (
    NEXT_STEP,
    Attempt,
    BadRequest,
    FailureClass,
    Outcome,
    Status,
    Throttled,
    Truncated,
    classify,
    final_attempts,
    outcome_of,
    should_stop,
    verdict,
)

ENV, THROTTLED, DECODER, PIPELINE = (
    FailureClass.ENVIRONMENT,
    FailureClass.THROTTLED,
    FailureClass.DECODER,
    FailureClass.PIPELINE,
)


def decode_error() -> json.JSONDecodeError:
    try:
        json.loads("{not json")
    except json.JSONDecodeError as error:
        return error
    raise AssertionError("unreachable")


class TestClassify:
    @pytest.mark.parametrize(
        ("error", "expected"),
        [
            (TimeoutError(), ENV),
            (ConnectionError(), ENV),
            (ConnectionResetError(), ENV),
            (BrokenPipeError(), ENV),
            (PermissionError(), ENV),
            (Throttled(), THROTTLED),
            (Truncated(), DECODER),
            (decode_error(), DECODER),
            (BadRequest(), PIPELINE),
            (AssertionError(), PIPELINE),
            (ValueError("odd"), PIPELINE),
            (KeyError("x"), PIPELINE),
            (RuntimeError(), PIPELINE),
            (OSError(), PIPELINE),
            (FileNotFoundError(), PIPELINE),
        ],
    )
    def test_each_row_of_the_table(self, error: Exception, expected: FailureClass) -> None:
        assert classify(error) is expected

    def test_a_json_error_is_a_value_error_and_is_still_a_decoder_failure(self) -> None:
        assert isinstance(decode_error(), ValueError)
        assert classify(decode_error()) is DECODER

    def test_rules_are_tried_in_order(self) -> None:
        class Both(Throttled, TimeoutError):
            pass

        class Late(Truncated, BadRequest):
            pass

        assert classify(Both()) is ENV
        assert classify(Late()) is DECODER

    def test_there_is_a_next_step_for_every_class(self) -> None:
        assert set(NEXT_STEP) == set(FailureClass)


class TestOutcomeOf:
    def test_a_pass_is_passed(self) -> None:
        assert outcome_of(None) is Outcome.PASSED

    @pytest.mark.parametrize("failure", [ENV, THROTTLED])
    def test_environment_and_throttled_are_inconclusive(self, failure: FailureClass) -> None:
        assert outcome_of(failure) is Outcome.INCONCLUSIVE

    @pytest.mark.parametrize("failure", [DECODER, PIPELINE])
    def test_decoder_and_pipeline_are_failed(self, failure: FailureClass) -> None:
        assert outcome_of(failure) is Outcome.FAILED

    def test_a_bad_request_is_always_failed(self) -> None:
        assert outcome_of(classify(BadRequest())) is Outcome.FAILED


def attempt(
    scenario: str, repeat: int, number: int, failure: FailureClass | None = None
) -> Attempt:
    return Attempt(scenario, repeat, number, 0.1, outcome_of(failure), failure)


class TestFinalAttempts:
    def test_the_highest_attempt_number_decides_the_repeat(self) -> None:
        attempts = [attempt("a", 1, 1, ENV), attempt("a", 1, 2), attempt("a", 2, 1, PIPELINE)]
        decided = final_attempts(attempts)
        assert decided["a", 1].outcome is Outcome.PASSED
        assert decided["a", 2].outcome is Outcome.FAILED
        assert len(decided) == 2

    def test_the_order_of_the_input_does_not_matter(self) -> None:
        attempts = [attempt("a", 1, 2), attempt("a", 1, 1, ENV)]
        assert final_attempts(attempts)["a", 1].number == 2

    def test_no_attempts(self) -> None:
        assert final_attempts([]) == {}


class TestVerdict:
    def test_gate_when_everything_ran_and_passed(self) -> None:
        result = verdict(["a", "b"], [attempt("a", 1, 1), attempt("b", 1, 1)])
        assert result.status is Status.GATE
        assert result.reasons == ()

    def test_a_retry_that_passed_does_not_count_against_the_run(self) -> None:
        assert verdict(["a"], [attempt("a", 1, 1, ENV), attempt("a", 1, 2)]).status is Status.GATE

    def test_a_scenario_without_an_attempt_is_not_a_gate(self) -> None:
        result = verdict(["a", "b"], [attempt("a", 1, 1)])
        assert result.status is Status.NOT_A_GATE
        assert result.reasons == ("scenario 'b' has no attempts",)

    def test_a_failure_is_not_a_gate(self) -> None:
        result = verdict(
            ["a"], [attempt("a", 1, 1), attempt("a", 2, 1, PIPELINE), attempt("a", 3, 1)]
        )
        assert result.status is Status.NOT_A_GATE
        assert result.reasons == ("scenario 'a': 1 of 3 repeats failed",)

    def test_a_decoder_failure_is_a_failure(self) -> None:
        assert (
            verdict(["a"], [attempt("a", 1, 1), attempt("a", 2, 1, DECODER)]).status
            is Status.NOT_A_GATE
        )

    def test_an_inconclusive_repeat_is_not_a_gate(self) -> None:
        result = verdict(
            ["a"], [attempt("a", 1, 1), attempt("a", 2, 1, ENV), attempt("a", 2, 2, THROTTLED)]
        )
        assert result.status is Status.NOT_A_GATE
        assert result.reasons == ("scenario 'a': 1 of 2 repeats inconclusive",)

    def test_a_run_where_nothing_failed_and_everything_was_inconclusive_is_not_a_gate(self) -> None:
        attempts = [attempt(name, 1, 1, ENV) for name in "abc"]
        result = verdict(list("abc"), attempts)
        assert result.status is Status.NOT_A_GATE
        assert "no repeat passed" in result.reasons
        assert len(result.reasons) == 4

    def test_one_pass_among_inconclusive_repeats_is_still_not_a_gate(self) -> None:
        attempts = [attempt("a", 1, 1), attempt("b", 1, 1, ENV)]
        assert verdict(["a", "b"], attempts).status is Status.NOT_A_GATE

    def test_a_run_stopped_early_is_never_a_gate_and_says_so_first(self) -> None:
        result = verdict(["a"], [attempt("a", 1, 1)], stopped_early=True)
        assert result.status is Status.NOT_A_GATE
        assert result.reasons == ("the run was stopped early, so repeats are missing",)

    def test_the_stop_reason_comes_before_the_others(self) -> None:
        result = verdict(["a"], [attempt("a", 1, 1, PIPELINE)], stopped_early=True)
        assert result.reasons[0].startswith("the run was stopped early")
        assert len(result.reasons) == 3

    def test_a_run_that_was_not_stopped_has_no_stop_reason(self) -> None:
        assert verdict(["a"], [attempt("a", 1, 1)], stopped_early=False).reasons == ()

    def test_no_attempts_and_no_scenarios_is_not_a_gate(self) -> None:
        result = verdict([], [])
        assert result.status is Status.NOT_A_GATE
        assert result.reasons == ("no repeat passed",)

    def test_a_failure_in_a_scenario_that_was_not_expected_still_counts(self) -> None:
        result = verdict(["a"], [attempt("a", 1, 1), attempt("typo", 1, 1, PIPELINE)])
        assert result.status is Status.NOT_A_GATE
        assert result.reasons == ("scenario 'typo': 1 of 1 repeats failed",)

    def test_reasons_follow_the_order_of_the_expected_scenarios(self) -> None:
        attempts = [attempt("b", 1, 1, PIPELINE), attempt("a", 1, 1, PIPELINE)]
        assert [r.split("'")[1] for r in verdict(["a", "b"], attempts).reasons[:2]] == ["a", "b"]


class TestShouldStop:
    def done(self, inconclusive: int, total: int) -> list[Outcome]:
        return [Outcome.INCONCLUSIVE] * inconclusive + [Outcome.PASSED] * (total - inconclusive)

    def test_not_before_enough_repeats_have_finished(self) -> None:
        assert not should_stop(self.done(3, 3))
        assert should_stop(self.done(4, 4))

    def test_the_share_boundary_is_inclusive(self) -> None:
        # The default share is 0.6.
        assert should_stop(self.done(3, 5))
        assert not should_stop(self.done(2, 5))
        assert should_stop(self.done(6, 10))
        assert not should_stop(self.done(5, 10))

    def test_the_comparison_is_exact_where_floating_point_is_not(self) -> None:
        # 0.14 * 100 is 14.000000000000002, so a float comparison says 14 of 100 is short.
        assert 0.14 * 100 > 14
        assert should_stop(self.done(14, 100), min_repeats=4, share=0.14)
        assert not should_stop(self.done(13, 100), min_repeats=4, share=0.14)
        assert should_stop(self.done(7, 100), min_repeats=4, share=0.07)

    def test_failed_repeats_are_not_inconclusive(self) -> None:
        assert not should_stop([Outcome.FAILED] * 10)

    def test_parameters(self) -> None:
        assert should_stop(self.done(1, 2), min_repeats=2, share=1 / 2)
        assert not should_stop(self.done(1, 3), min_repeats=2, share=0.5)
        assert should_stop(self.done(10, 10), min_repeats=10, share=1.0)
        assert not should_stop(self.done(9, 10), min_repeats=10, share=1.0)

    def test_nothing_finished_is_not_a_stop(self) -> None:
        assert not should_stop([])

    @pytest.mark.parametrize(
        ("min_repeats", "share"), [(0, 0.5), (-1, 0.5), (5, 0), (5, -0.1), (5, 1.1)]
    )
    def test_bad_parameters_raise(self, min_repeats: int, share: float) -> None:
        with pytest.raises(ValueError):
            should_stop([], min_repeats=min_repeats, share=share)


_FAILURES = st.sampled_from([None, ENV, THROTTLED, DECODER, PIPELINE])


@given(st.lists(_FAILURES, min_size=1, max_size=12))
def test_a_gate_never_has_a_failed_or_inconclusive_repeat(
    failures: list[FailureClass | None],
) -> None:
    attempts = [attempt("a", i, 1, f) for i, f in enumerate(failures)]
    result = verdict(["a"], attempts)
    clean = all(f is None for f in failures)
    assert (result.status is Status.GATE) == clean
    assert bool(result.reasons) == (not clean)
