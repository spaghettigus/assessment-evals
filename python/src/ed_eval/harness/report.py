"""Renders a run as Markdown. The same input always gives the same text.

See `spec/harness.md`, section `report`.
"""

from __future__ import annotations

import math
from collections.abc import Sequence

from ed_eval import stats

from .gate import NEXT_STEP, Attempt, FailureClass, Outcome, Status, final_attempts, verdict
from .runner import Run
from .soft_check import rates

_VERDICT_TEXT = {
    Status.GATE: "Every scenario ran, none failed, none was inconclusive, and one passed.",
    Status.NOT_A_GATE: "This run has not shown that a release is safe, for these reasons:",
}


def percentile(values: Sequence[float], q: float) -> float:
    """Nearest-rank percentile: the value at position `ceil(q * n)` of the sorted values, counting
    from 1. It is always one of the observed values."""
    if not values:
        raise ValueError("there are no values")
    if not 0 <= q <= 1:
        raise ValueError("q must be between 0 and 1")
    # The rounding keeps 0.07 * 100, which is 7.000000000000001, from rounding up to rank 8.
    rank = max(1, math.ceil(round(q * len(values), 9)))
    return sorted(values)[rank - 1]


def table(headers: Sequence[str], rows: Sequence[Sequence[str]], align: str) -> str:
    """A Markdown table padded so that the columns line up as plain text.

    `align` has one letter per column: `l` for left, `r` for right.
    """
    if len(align) != len(headers) or any(len(row) != len(headers) for row in rows):
        raise ValueError("every row and `align` need one entry per header")
    widths = [max(3, *(len(r[i]) for r in (headers, *rows))) for i in range(len(headers))]

    def line(cells: Sequence[str]) -> str:
        padded = (
            c.rjust(w) if a == "r" else c.ljust(w)
            for c, w, a in zip(cells, widths, align, strict=True)
        )
        return "| " + " | ".join(padded) + " |"

    rule = (
        "-" * (w - 1) + ":" if a == "r" else ":" + "-" * (w - 1)
        for w, a in zip(widths, align, strict=True)
    )
    return "\n".join([line(headers), "| " + " | ".join(rule) + " |", *(line(r) for r in rows)])


def percent(value: float | None) -> str:
    return "n/a" if value is None else f"{value:.0%}"


def render(run: Run, baseline: Run | None = None) -> str:
    sections = [
        "# Evaluation report",
        _verdict_section(run),
        _scenario_section(run, baseline),
        _soft_section(run),
        _failure_section(run),
        _elapsed_section(run),
    ]
    return "\n\n".join(sections) + "\n"


def _verdict_section(run: Run) -> str:
    result = verdict(run.scenarios, run.attempts, run.stopped_early)
    lines = ["## Verdict", "", f"**{result.status.value}**. {_VERDICT_TEXT[result.status]}"]
    if result.reasons:
        lines += ["", *(f"- {reason}" for reason in result.reasons)]
    return "\n".join(lines)


def _tally(run: Run, scenario: str) -> tuple[int, int, int]:
    """Passes, conclusive repeats and inconclusive repeats. An inconclusive repeat is shown and is
    not in the rate."""
    outcomes = [a.outcome for a in final_attempts(run.attempts).values() if a.scenario == scenario]
    passed = outcomes.count(Outcome.PASSED)
    return passed, passed + outcomes.count(Outcome.FAILED), outcomes.count(Outcome.INCONCLUSIVE)


def _scenario_section(run: Run, baseline: Run | None) -> str:
    headers = ["Scenario", "Passes", "Rate", "95% interval", "Inconclusive"]
    align = "lrrrr"
    if baseline is not None:
        headers += ["Baseline passes", "Against baseline"]
        align += "rl"
    rows: list[list[str]] = []
    for name in _scenario_names(run):
        passed, conclusive, inconclusive = _tally(run, name)
        interval = stats.wilson(passed, conclusive)
        row = [
            name,
            f"{passed}/{conclusive}",
            percent(passed / conclusive if conclusive else None),
            "n/a" if interval is None else f"{percent(interval.low)} to {percent(interval.high)}",
            str(inconclusive),
        ]
        if baseline is not None:
            row += _against(name, passed, conclusive, baseline)
        rows.append(row)
    return "## Scenarios\n\n" + table(headers, rows, align)


def _scenario_names(run: Run) -> list[str]:
    """The expected scenarios, then any other that ran, because the verdict counts those too."""
    return list(dict.fromkeys([*run.scenarios, *sorted({a.scenario for a in run.attempts})]))


def _against(name: str, passed: int, conclusive: int, baseline: Run) -> list[str]:
    """The baseline's passes, and the verdict on this run against them."""
    if name not in _scenario_names(baseline):
        return ["n/a", "not in baseline"]
    before_passed, before_conclusive, _ = _tally(baseline, name)
    verdict_ = stats.compare(
        stats.Runs(before_passed, before_conclusive), stats.Runs(passed, conclusive)
    )
    return [f"{before_passed}/{before_conclusive}", verdict_.value]


def _soft_section(run: Run) -> str:
    # Only the attempt that decided a repeat counts, so a retried attempt is not counted twice.
    deciding = {(a.scenario, a.repeat, a.number) for a in final_attempts(run.attempts).values()}
    notes = [o.note for o in run.observations if (o.scenario, o.repeat, o.attempt) in deciding]
    if not notes:
        return "## Soft checks\n\nNo soft check was recorded."
    rows = [
        [r.name, str(r.met), str(r.missed), str(r.skipped), percent(r.miss_rate)]
        for r in rates(notes).values()
    ]
    return "## Soft checks\n\n" + table(
        ["Check", "Met", "Missed", "Skipped", "Miss rate"], rows, "lrrrr"
    )


def _failure_section(run: Run) -> str:
    failed = [a for a in run.attempts if a.failure is not None]
    rows = [[c.value, str(sum(a.failure is c for a in failed)), NEXT_STEP[c]] for c in FailureClass]
    lines = ["## Failures by class", "", table(["Class", "Attempts", "Next step"], rows, "lrl")]
    if failed:
        lines += ["", *(_failure_line(a, run) for a in failed)]
    return "\n".join(lines)


def _failure_line(attempt: Attempt, run: Run) -> str:
    last = final_attempts(run.attempts)[attempt.scenario, attempt.repeat]
    retried = " It was retried." if last.number > attempt.number else ""
    return (
        f"- `{attempt.scenario}`, repeat {attempt.repeat}, attempt {attempt.number}: "
        f"{attempt.detail}.{retried}"
    )


def _elapsed_section(run: Run) -> str:
    if not run.attempts:
        return "## Elapsed time\n\nNo attempt was made."
    times = [a.elapsed for a in run.attempts]
    rows = [
        [label, f"{percentile(times, q):.3f}"]
        for label, q in (
            ("Median", 0.5),
            ("95th percentile", 0.95),
            ("99th percentile", 0.99),
            ("Maximum", 1.0),
        )
    ]
    return f"## Elapsed time\n\nSeconds per attempt, over {len(times)} attempts.\n\n" + table(
        ["Statistic", "Seconds"], rows, "lr"
    )
