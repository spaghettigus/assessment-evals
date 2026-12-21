"""The runner: repeats, retries, elapsed time from the injected clock, and soft checks."""

from __future__ import annotations

from collections.abc import Sequence

import pytest

from ed_eval.harness import (
    BadRequest,
    Context,
    FailureClass,
    Outcome,
    Scenario,
    SoftOutcome,
    Status,
    Throttled,
    Truncated,
    run,
    should_stop,
    verdict,
)


class Ticker:
    """A clock that advances by 0.5 each time it is read."""

    def __init__(self) -> None:
        self.now = 0.0
        self.reads = 0

    def __call__(self) -> float:
        self.reads += 1
        self.now += 0.5
        return self.now


def passing(context: Context) -> None:
    return None


def scripted(*errors: Exception | None) -> Scenario:
    """A scenario that raises the given errors on its first attempts, then passes."""
    queue = list(errors)

    def body(context: Context) -> None:
        if queue and (error := queue.pop(0)) is not None:
            raise error

    return Scenario("s", body)


def test_every_scenario_runs_every_repeat_in_order() -> None:
    result = run([Scenario("a", passing), Scenario("b", passing)], repeats=3, clock=Ticker())
    assert [(a.scenario, a.repeat, a.number) for a in result.attempts] == [
        ("a", 1, 1), ("a", 2, 1), ("a", 3, 1), ("b", 1, 1), ("b", 2, 1), ("b", 3, 1),
    ]  # fmt: skip
    assert all(a.outcome is Outcome.PASSED and a.failure is None for a in result.attempts)
    assert result.scenarios == ("a", "b")


def test_elapsed_time_comes_from_the_injected_clock() -> None:
    ticker = Ticker()
    result = run([Scenario("a", passing)], repeats=2, clock=ticker)
    assert [a.elapsed for a in result.attempts] == [0.5, 0.5]
    assert ticker.reads == 4


def test_the_default_clock_is_monotonic_and_gives_non_negative_times() -> None:
    assert all(a.elapsed >= 0 for a in run([Scenario("a", passing)], repeats=2).attempts)


class TestRetries:
    def test_an_environment_failure_is_tried_again_and_may_pass(self) -> None:
        result = run([scripted(TimeoutError("slow"))], repeats=1, clock=Ticker())
        assert [(a.number, a.outcome) for a in result.attempts] == [
            (1, Outcome.INCONCLUSIVE),
            (2, Outcome.PASSED),
        ]
        assert result.attempts[0].failure is FailureClass.ENVIRONMENT
        assert result.attempts[0].detail == "TimeoutError: slow"

    def test_a_throttled_failure_is_tried_again(self) -> None:
        result = run([scripted(Throttled("busy"))], repeats=1, clock=Ticker())
        assert [a.failure for a in result.attempts] == [FailureClass.THROTTLED, None]

    def test_retries_stop_at_max_attempts(self) -> None:
        result = run([scripted(*[TimeoutError()] * 5)], repeats=1, max_attempts=3, clock=Ticker())
        assert [a.number for a in result.attempts] == [1, 2, 3]
        assert result.attempts[-1].outcome is Outcome.INCONCLUSIVE

    def test_one_attempt_means_no_retry(self) -> None:
        result = run([scripted(TimeoutError())], repeats=1, max_attempts=1, clock=Ticker())
        assert len(result.attempts) == 1

    @pytest.mark.parametrize(
        "error", [AssertionError("no"), BadRequest("no"), Truncated("no"), ValueError("no")]
    )
    def test_other_failures_are_not_tried_again(self, error: Exception) -> None:
        result = run([scripted(error)], repeats=1, clock=Ticker())
        assert len(result.attempts) == 1
        assert result.attempts[0].outcome is Outcome.FAILED

    def test_each_repeat_has_its_own_attempt_budget(self) -> None:
        errors = [TimeoutError(), TimeoutError(), TimeoutError(), TimeoutError()]
        result = run([scripted(*errors)], repeats=2, max_attempts=2, clock=Ticker())
        assert [(a.repeat, a.number) for a in result.attempts] == [(1, 1), (1, 2), (2, 1), (2, 2)]

    def test_a_pass_stops_the_repeat(self) -> None:
        assert len(run([Scenario("a", passing)], repeats=1, max_attempts=5).attempts) == 1


def test_the_failure_detail_is_one_line() -> None:
    def body(context: Context) -> None:
        raise AssertionError("first line\nsecond  line\t| with a bar")

    detail = run([Scenario("a", body)], repeats=1).attempts[0].detail
    assert detail == "AssertionError: first line second line | with a bar"


def test_a_base_exception_is_not_swallowed() -> None:
    def body(context: Context) -> None:
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        run([Scenario("a", body)], repeats=1)


class TestSoftChecks:
    def test_each_note_is_kept_with_the_attempt_that_made_it(self) -> None:
        def body(context: Context) -> None:
            context.note(
                "judge",
                SoftOutcome.MET if context.repeat == 1 else SoftOutcome.MISSED,
                f"r{context.repeat}",
            )

        result = run([Scenario("a", body)], repeats=2, clock=Ticker())
        assert [
            (o.scenario, o.repeat, o.attempt, o.note.name, o.note.outcome, o.note.detail)
            for o in result.observations
        ] == [
            ("a", 1, 1, "judge", SoftOutcome.MET, "r1"),
            ("a", 2, 1, "judge", SoftOutcome.MISSED, "r2"),
        ]

    def test_a_soft_check_never_fails_a_scenario(self) -> None:
        def body(context: Context) -> None:
            context.note("judge", SoftOutcome.MISSED)

        assert run([Scenario("a", body)], repeats=3).attempts[0].outcome is Outcome.PASSED

    def test_notes_from_an_attempt_that_failed_are_kept(self) -> None:
        def body(context: Context) -> None:
            context.note("judge", SoftOutcome.MET)
            if context.attempt == 1:
                raise TimeoutError

        result = run([Scenario("a", body)], repeats=1, clock=Ticker())
        assert [(o.attempt, o.note.name) for o in result.observations] == [
            (1, "judge"),
            (2, "judge"),
        ]

    def test_the_context_tells_a_scenario_which_repeat_and_attempt_it_is(self) -> None:
        seen: list[tuple[int, int]] = []

        def body(context: Context) -> None:
            seen.append((context.repeat, context.attempt))
            if context.attempt == 1:
                raise TimeoutError

        run([Scenario("a", body)], repeats=2, clock=Ticker())
        assert seen == [(1, 1), (1, 2), (2, 1), (2, 2)]

    def test_a_bad_note_name_is_a_failure_of_the_scenario_not_a_silent_skip(self) -> None:
        def body(context: Context) -> None:
            context.note("a|b", SoftOutcome.MET)

        attempt = run([Scenario("a", body)], repeats=1).attempts[0]
        assert attempt.outcome is Outcome.FAILED
        assert attempt.detail.startswith("ValueError")


class TestArguments:
    def test_no_scenarios(self) -> None:
        with pytest.raises(ValueError, match="no scenarios"):
            run([], repeats=1)

    @pytest.mark.parametrize(("repeats", "max_attempts"), [(0, 2), (-1, 2), (1, 0)])
    def test_counts_below_one(self, repeats: int, max_attempts: int) -> None:
        with pytest.raises(ValueError):
            run([Scenario("a", passing)], repeats=repeats, max_attempts=max_attempts)

    def test_duplicate_names(self) -> None:
        with pytest.raises(ValueError, match="unique"):
            run([Scenario("a", passing), Scenario("a", passing)], repeats=1)

    @pytest.mark.parametrize("name", ["", "a|b", "a\nb"])
    def test_names_that_would_break_a_table(self, name: str) -> None:
        with pytest.raises(ValueError):
            run([Scenario(name, passing)], repeats=1)


class TestStopWhen:
    def failing(self, context: Context) -> None:
        raise TimeoutError

    def test_a_run_without_stop_when_is_not_stopped(self) -> None:
        assert run([Scenario("a", passing)], repeats=2, clock=Ticker()).stopped_early is False

    def test_a_stop_function_that_never_fires_changes_nothing(self) -> None:
        result = run([Scenario("a", passing)], repeats=3, clock=Ticker(), stop_when=lambda o: False)
        assert (len(result.attempts), result.stopped_early) == (3, False)

    def test_it_is_asked_after_each_repeat_with_the_outcomes_so_far(self) -> None:
        seen: list[tuple[Outcome, ...]] = []

        def stop_when(outcomes: Sequence[Outcome]) -> bool:
            seen.append(tuple(outcomes))
            return False

        run([scripted(AssertionError("no"))], repeats=3, clock=Ticker(), stop_when=stop_when)
        assert seen == [
            (Outcome.FAILED,),
            (Outcome.FAILED, Outcome.PASSED),
            (Outcome.FAILED, Outcome.PASSED, Outcome.PASSED),
        ]

    def test_a_repeat_that_took_two_attempts_counts_once_with_its_last_outcome(self) -> None:
        seen: list[tuple[Outcome, ...]] = []

        def stop_when(outcomes: Sequence[Outcome]) -> bool:
            seen.append(tuple(outcomes))
            return False

        run([scripted(TimeoutError())], repeats=1, clock=Ticker(), stop_when=stop_when)
        assert seen == [(Outcome.PASSED,)]

    def test_the_run_ends_where_the_function_says_and_records_it(self) -> None:
        result = run(
            [Scenario("a", self.failing), Scenario("b", passing)],
            repeats=4,
            max_attempts=1,
            clock=Ticker(),
            stop_when=lambda outcomes: len(outcomes) >= 3,
        )
        assert result.stopped_early is True
        assert [(a.scenario, a.repeat) for a in result.attempts] == [("a", 1), ("a", 2), ("a", 3)]
        assert result.scenarios == ("a", "b")

    def test_stopping_on_the_last_repeat_is_still_recorded_as_stopped(self) -> None:
        result = run(
            [Scenario("a", passing)], repeats=2, clock=Ticker(), stop_when=lambda o: len(o) == 2
        )
        assert result.stopped_early is True
        assert len(result.attempts) == 2

    def test_should_stop_ends_a_run_through_an_outage(self) -> None:
        result = run(
            [Scenario("a", self.failing)],
            repeats=50,
            max_attempts=2,
            clock=Ticker(),
            stop_when=should_stop,
        )
        assert result.stopped_early is True
        # Four repeats of two attempts each, and then the rule fires.
        assert len(result.attempts) == 8

    def test_should_stop_leaves_a_healthy_run_alone(self) -> None:
        result = run([Scenario("a", passing)], repeats=20, clock=Ticker(), stop_when=should_stop)
        assert (len(result.attempts), result.stopped_early) == (20, False)

    def test_the_verdict_of_a_stopped_run_is_not_a_gate_with_that_reason(self) -> None:
        result = run(
            [Scenario("a", passing)], repeats=5, clock=Ticker(), stop_when=lambda o: len(o) == 2
        )
        outcome = verdict(result.scenarios, result.attempts, result.stopped_early)
        assert outcome.status is Status.NOT_A_GATE
        assert outcome.reasons == ("the run was stopped early, so repeats are missing",)
