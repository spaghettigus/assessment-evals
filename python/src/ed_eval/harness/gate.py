"""Classes of failure, the outcome of a repeat, and whether a run is fit to gate a release.

A failed attempt is classed before anyone acts on it, because the next step differs by class.
See `spec/harness.md`, section `gate`.
"""

from __future__ import annotations

import json
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction


class Throttled(Exception):
    """The provider refused service after the retry budget was spent."""


class Truncated(Exception):
    """The response stopped at an output limit."""


class BadRequest(Exception):
    """The provider rejected the request as malformed, which fails the same way every time."""


class FailureClass(StrEnum):
    ENVIRONMENT = "environment"
    THROTTLED = "throttled"
    DECODER = "decoder"
    PIPELINE = "pipeline"


NEXT_STEP: dict[FailureClass, str] = {
    FailureClass.ENVIRONMENT: "Run it again",
    FailureClass.THROTTLED: "Run it again later",
    FailureClass.DECODER: "Look at output limits and the response format",
    FailureClass.PIPELINE: "Read the failure",
}


class Outcome(StrEnum):
    PASSED = "passed"
    FAILED = "failed"
    INCONCLUSIVE = "inconclusive"


class Status(StrEnum):
    GATE = "gate"
    NOT_A_GATE = "not_a_gate"


@dataclass(frozen=True, slots=True)
class Attempt:
    scenario: str
    repeat: int
    number: int
    elapsed: float
    outcome: Outcome
    failure: FailureClass | None = None
    detail: str = ""


@dataclass(frozen=True, slots=True)
class GateVerdict:
    status: Status
    reasons: tuple[str, ...]


def classify(error: BaseException) -> FailureClass:
    """Rules are tried in order and the last is the default: a failure nobody recognizes is the
    pipeline's until it is shown to be something else."""
    if isinstance(error, TimeoutError | ConnectionError | PermissionError):
        return FailureClass.ENVIRONMENT
    if isinstance(error, Throttled):
        return FailureClass.THROTTLED
    if isinstance(error, Truncated | json.JSONDecodeError):
        return FailureClass.DECODER
    return FailureClass.PIPELINE


def outcome_of(failure: FailureClass | None) -> Outcome:
    """`None` is an attempt that passed. A bad request is a pipeline failure, so it always fails."""
    if failure is None:
        return Outcome.PASSED
    if failure in (FailureClass.ENVIRONMENT, FailureClass.THROTTLED):
        return Outcome.INCONCLUSIVE
    return Outcome.FAILED


def final_attempts(attempts: Iterable[Attempt]) -> dict[tuple[str, int], Attempt]:
    """The attempt that decides each repeat of each scenario: the one with the highest number."""
    last: dict[tuple[str, int], Attempt] = {}
    for attempt in attempts:
        key = (attempt.scenario, attempt.repeat)
        if key not in last or attempt.number > last[key].number:
            last[key] = attempt
    return last


def verdict(
    expected: Sequence[str], attempts: Sequence[Attempt], stopped_early: bool = False
) -> GateVerdict:
    """`gate` only when every expected scenario has an attempt, no repeat failed, no repeat is
    inconclusive and one passed. A run in which nothing failed and three repeats were inconclusive
    has not shown that a release is safe, and it is not reported as though it had. A run that was
    stopped early is never a gate."""
    decided = final_attempts(attempts).values()
    reasons: list[str] = []
    if stopped_early:
        reasons.append("the run was stopped early, so repeats are missing")
    ran = {a.scenario for a in attempts}
    reasons += [f"scenario {name!r} has no attempts" for name in expected if name not in ran]
    # A scenario that was not expected still counts: a failure is not excused by a typo in the list.
    for name in dict.fromkeys([*expected, *sorted(ran)]):
        mine = [a.outcome for a in decided if a.scenario == name]
        for outcome in (Outcome.FAILED, Outcome.INCONCLUSIVE):
            count = mine.count(outcome)
            if count:
                reasons.append(f"scenario {name!r}: {count} of {len(mine)} repeats {outcome.value}")
    if not any(a.outcome is Outcome.PASSED for a in decided):
        reasons.append("no repeat passed")
    return GateVerdict(Status.NOT_A_GATE if reasons else Status.GATE, tuple(reasons))


def should_stop(outcomes: Collection[Outcome], min_repeats: int = 4, share: float = 0.6) -> bool:
    """True when enough repeats have finished and enough of them are inconclusive.

    A run through a provider outage produces no evidence, and stopping it saves the rest of
    the cost. The comparison is exact: `0.14 * 100` is `14.000000000000002` in floating point, and
    14 of 100 must still meet a share of 0.14.
    """
    if min_repeats < 1 or not 0 < share <= 1:
        raise ValueError("min_repeats must be at least 1 and share must be in (0, 1]")
    if len(outcomes) < min_repeats:
        return False
    inconclusive = sum(1 for o in outcomes if o is Outcome.INCONCLUSIVE)
    return inconclusive >= Fraction(str(share)) * len(outcomes)
