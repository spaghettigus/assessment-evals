"""Soft checks: observations with a rate, kept apart from hard checks that fail a scenario.

A judge model's opinion of one sample is the main case, because it is not a defect a student
would meet. See `spec/harness.md`, section `soft_check`.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum


class SoftOutcome(StrEnum):
    MET = "met"
    MISSED = "missed"
    # The check could not be made, for example because the judge call failed.
    SKIPPED = "skipped"


@dataclass(frozen=True, slots=True)
class Note:
    name: str
    outcome: SoftOutcome
    detail: str = ""


@dataclass(frozen=True, slots=True)
class Rate:
    name: str
    met: int
    missed: int
    skipped: int

    @property
    def miss_rate(self) -> float | None:
        """Missed over evaluated. A skipped check is in neither count, so a provider fault is
        never read as a pass or as a miss."""
        evaluated = self.met + self.missed
        return self.missed / evaluated if evaluated else None


def require_name(name: str) -> None:
    """Names go into Markdown table cells and `|`-separated keys, so they stay on one line."""
    if not name or "|" in name or name.splitlines() != [name]:
        raise ValueError(
            f"{name!r} is not a usable name: it must be non-empty with no | or line break"
        )


def note(name: str, outcome: SoftOutcome, detail: str = "") -> Note:
    require_name(name)
    return Note(name, SoftOutcome(outcome), detail)


def rates(notes: Iterable[Note]) -> dict[str, Rate]:
    """The counts for each name, ordered by name so a report does not depend on call order."""
    counts: dict[str, dict[SoftOutcome, int]] = {}
    for item in notes:
        per_name = counts.setdefault(item.name, dict.fromkeys(SoftOutcome, 0))
        per_name[item.outcome] += 1
    return {
        name: Rate(name, c[SoftOutcome.MET], c[SoftOutcome.MISSED], c[SoftOutcome.SKIPPED])
        for name, c in sorted(counts.items())
    }
