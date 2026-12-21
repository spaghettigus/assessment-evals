"""Runs scenarios several times and keeps every attempt and every soft check.

See `spec/harness.md`, section `runner`.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from .gate import Attempt, FailureClass, Outcome, classify, outcome_of
from .soft_check import Note, SoftOutcome, note, require_name


class Context:
    """What a scenario receives. `repeat` and `attempt` count from 1, so a scripted model can
    vary by them."""

    def __init__(self, repeat: int, attempt: int) -> None:
        self.repeat = repeat
        self.attempt = attempt
        self.notes: list[Note] = []

    def note(self, name: str, outcome: SoftOutcome, detail: str = "") -> None:
        self.notes.append(note(name, outcome, detail))


@dataclass(frozen=True, slots=True)
class Scenario:
    """`body` raises to fail and calls `context.note` to record a soft check."""

    name: str
    body: Callable[[Context], None]


@dataclass(frozen=True, slots=True)
class Observation:
    """A soft check with the attempt that noted it."""

    scenario: str
    repeat: int
    attempt: int
    note: Note


@dataclass(frozen=True, slots=True)
class Run:
    scenarios: tuple[str, ...]
    attempts: tuple[Attempt, ...]
    observations: tuple[Observation, ...]
    # True when `stop_when` ended the run before every repeat had been made.
    stopped_early: bool = False


def run(
    scenarios: Sequence[Scenario],
    repeats: int,
    max_attempts: int = 2,
    clock: Callable[[], float] = time.monotonic,
    stop_when: Callable[[Sequence[Outcome]], bool] | None = None,
) -> Run:
    """Run each scenario `repeats` times. An attempt that fails as `environment` or `throttled` is
    tried again, up to `max_attempts` attempts for that repeat.

    `stop_when` is asked after each repeat with the outcomes of the repeats finished so far, and
    `gate.should_stop` is the one intended. When it returns true the run ends there."""
    if not scenarios:
        raise ValueError("there are no scenarios to run")
    if repeats < 1 or max_attempts < 1:
        raise ValueError("repeats and max_attempts must be at least 1")
    names = [s.name for s in scenarios]
    for name in names:
        require_name(name)
    if len(set(names)) != len(names):
        raise ValueError("scenario names must be unique")

    attempts: list[Attempt] = []
    observations: list[Observation] = []
    outcomes: list[Outcome] = []
    for scenario in scenarios:
        for repeat in range(1, repeats + 1):
            for number in range(1, max_attempts + 1):
                attempt, notes = _attempt(scenario, repeat, number, clock)
                attempts.append(attempt)
                observations += [Observation(scenario.name, repeat, number, n) for n in notes]
                if attempt.outcome is not Outcome.INCONCLUSIVE:
                    break
            outcomes.append(attempts[-1].outcome)
            if stop_when is not None and stop_when(tuple(outcomes)):
                return Run(tuple(names), tuple(attempts), tuple(observations), stopped_early=True)
    return Run(tuple(names), tuple(attempts), tuple(observations))


def _attempt(
    scenario: Scenario, repeat: int, number: int, clock: Callable[[], float]
) -> tuple[Attempt, list[Note]]:
    context = Context(repeat, number)
    failure: FailureClass | None = None
    detail = ""
    started = clock()
    try:
        scenario.body(context)
    except Exception as error:
        failure = classify(error)
        # One line, because the report prints it inside a list item.
        detail = " ".join(f"{type(error).__name__}: {error}".split())
    elapsed = clock() - started
    attempt = Attempt(scenario.name, repeat, number, elapsed, outcome_of(failure), failure, detail)
    return attempt, context.notes
