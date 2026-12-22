"""How far two graders agree, and the final grade of each item.

Before a grader's labels are used to judge anything, they are compared with a second grader's
labels for the same items. The graders can be people or models, and each grades without seeing
the other's grades. See `spec/harness.md`, section `agreement`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum

from ed_eval import stats


class GradeSetError(ValueError):
    """A grade set that cannot be compared. Every such case is an error because a join that drops
    a row without saying so gives a biased result."""


class Source(StrEnum):
    AGREED = "agreed"
    ADJUDICATED = "adjudicated"


@dataclass(frozen=True, slots=True)
class Grade:
    item: str
    grade: str


@dataclass(frozen=True, slots=True)
class Joined:
    item: str
    first: str
    second: str


@dataclass(frozen=True, slots=True)
class Agreement:
    """`matrix[i][j]` counts items graded `categories[i]` by the first and `[j]` by the second."""

    categories: tuple[str, ...]
    matrix: tuple[tuple[int, ...], ...]
    raw: float
    kappa: float | None


@dataclass(frozen=True, slots=True)
class Final:
    item: str
    grade: str
    source: Source


@dataclass(frozen=True, slots=True)
class Finalized:
    grades: tuple[Final, ...]
    # Items the graders disagreed on and nobody has adjudicated yet. Empty unless `partial`.
    pending: tuple[str, ...]


def join(first: Sequence[Grade], second: Sequence[Grade]) -> tuple[Joined, ...]:
    """Pair the two sets by item, in the order of the first."""
    if not first or not second:
        raise GradeSetError("a grade set is empty")
    firsts, seconds = _by_item(first, "first"), _by_item(second, "second")
    if firsts.keys() != seconds.keys():
        lonely = sorted(firsts.keys() ^ seconds.keys())
        raise GradeSetError(f"items graded by one grader only: {lonely}")
    return tuple(Joined(item, grade, seconds[item]) for item, grade in firsts.items())


def _by_item(grades: Sequence[Grade], which: str) -> dict[str, str]:
    by_item: dict[str, str] = {}
    for grade in grades:
        if grade.item in by_item:
            raise GradeSetError(f"item {grade.item!r} appears twice in the {which} set")
        by_item[grade.item] = grade.grade
    return by_item


def agreement(joined: Sequence[Joined], categories: Sequence[str]) -> Agreement:
    """Confusion matrix, raw agreement and Cohen's kappa. A grade outside `categories` raises."""
    names = tuple(categories)
    if not names or len(set(names)) != len(names):
        raise ValueError("categories must be non-empty and distinct")
    if not joined:
        raise GradeSetError("there are no items to compare")
    position = {name: i for i, name in enumerate(names)}
    counts = [[0] * len(names) for _ in names]
    for row in joined:
        for grade in (row.first, row.second):
            if grade not in position:
                raise GradeSetError(
                    f"item {row.item!r} has grade {grade!r}, which is not in {list(names)}"
                )
        counts[position[row.first]][position[row.second]] += 1
    matrix = tuple(tuple(row) for row in counts)
    diagonal = sum(counts[i][i] for i in range(len(names)))
    return Agreement(names, matrix, diagonal / len(joined), stats.cohen_kappa(matrix))


def collapsed(joined: Sequence[Joined], groups: Mapping[str, Sequence[str]]) -> Agreement:
    """Agreement after merging categories, for a question such as "defective or not".

    `groups` maps a new name to the categories it merges. A category in two groups is ambiguous
    and raises. A grade that no group lists raises too, even when it equals a group's name.
    """
    merged: dict[str, str] = {}
    for name, members in groups.items():
        for member in members:
            if member in merged:
                raise ValueError(f"category {member!r} is in more than one group")
            merged[member] = name

    def rename(row: Joined, grade: str) -> str:
        # A grade no group lists is an error even when it equals a group's name.
        if grade not in merged:
            raise GradeSetError(f"item {row.item!r} has grade {grade!r}, which no group lists")
        return merged[grade]

    renamed = [Joined(r.item, rename(r, r.first), rename(r, r.second)) for r in joined]
    return agreement(renamed, list(groups))


def disagreements(joined: Sequence[Joined]) -> tuple[Joined, ...]:
    """The items for a third grader to adjudicate."""
    return tuple(row for row in joined if row.first != row.second)


def finalize(
    joined: Sequence[Joined], adjudications: Mapping[str, str], partial: bool = False
) -> Finalized:
    """Each item's final grade and where it came from.

    A disagreement without an adjudication raises, unless `partial`, which returns it as pending.
    An adjudication for an item the graders agreed on, or for an unknown item, raises: the
    caller has mixed up two item lists.
    """
    by_item = {row.item: row for row in joined}
    for item in adjudications:
        if item not in by_item:
            raise GradeSetError(f"adjudication for unknown item {item!r}")
        if by_item[item].first == by_item[item].second:
            raise GradeSetError(f"adjudication for item {item!r}, which the graders agreed on")
    final: list[Final] = []
    pending: list[str] = []
    for row in joined:
        if row.first == row.second:
            final.append(Final(row.item, row.first, Source.AGREED))
        elif row.item in adjudications:
            final.append(Final(row.item, adjudications[row.item], Source.ADJUDICATED))
        elif partial:
            pending.append(row.item)
        else:
            raise GradeSetError(f"item {row.item!r} is a disagreement with no adjudication")
    return Finalized(tuple(final), tuple(pending))
