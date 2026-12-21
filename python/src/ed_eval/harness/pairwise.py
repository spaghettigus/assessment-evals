"""Blind pairwise comparison of two candidates, asked in both orders.

A judge model favours a position, and the favoured position differs by model and by task
(Zheng et al., 2023). The harness asks twice with the candidates swapped and counts a win only
when both orders agree. See `spec/harness.md`, section `pairwise`.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from enum import StrEnum

from ed_eval import stats

from .replay import JsonObject

type Judge = Callable[[JsonObject], JsonObject]


class Winner(StrEnum):
    A = "A"
    B = "B"
    TIE = "tie"


@dataclass(frozen=True, slots=True)
class Arm:
    name: str
    outputs: Mapping[str, str]


@dataclass(frozen=True, slots=True)
class Order:
    """One question to the judge. `request` never names an arm; `a` and `b` do."""

    request: JsonObject
    a: str
    b: str
    verdict: Winner | None = None


@dataclass(frozen=True, slots=True)
class Pair:
    task: str
    first: Order
    second: Order


@dataclass(frozen=True, slots=True)
class Pairing:
    x: str
    y: str
    pairs: tuple[Pair, ...]
    # Tasks that one arm has no output for. They are left out and listed so that no row vanishes.
    unpaired: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Summary:
    """`ties` includes the `disagreed` ones. Wins, ties and errors add up to the tasks asked."""

    x: str
    y: str
    wins_x: int
    wins_y: int
    ties: int
    disagreed: int
    errors: int
    complete: int
    y_win_rate: float | None
    y_win_interval: stats.Interval | None
    swap_agreement: float | None
    slot_a_share: float | None


def build_pairs(tasks: Mapping[str, str], arm_x: Arm, arm_y: Arm, seed: int) -> Pairing:
    """Two judge requests for every task in `tasks` that both arms have an output for.

    `tasks` maps a task id to the text the judge is shown. A coin flip from `seed` decides which
    arm is `A` in the first request, and the second request is its swap.
    """
    if arm_x.name == arm_y.name:
        raise ValueError("the two arms need different names")
    coin = random.Random(seed)
    pairs: list[Pair] = []
    unpaired: list[str] = []
    for task in sorted(tasks):
        # The flip is drawn for every task, so a task one arm lacks does not shift the others.
        x_first = coin.random() < 0.5
        if task not in arm_x.outputs or task not in arm_y.outputs:
            unpaired.append(task)
            continue
        first, second = (arm_x, arm_y) if x_first else (arm_y, arm_x)
        pairs.append(
            Pair(
                task,
                _order(tasks[task], task, first, second),
                _order(tasks[task], task, second, first),
            )
        )
    return Pairing(arm_x.name, arm_y.name, tuple(pairs), tuple(unpaired))


def _order(text: str, task: str, a: Arm, b: Arm) -> Order:
    request: JsonObject = {"task": text, "A": a.outputs[task], "B": b.outputs[task]}
    return Order(request, a.name, b.name)


def ask(pairing: Pairing, judge: Judge) -> Pairing:
    """Put every request to the judge. A call that raises or answers oddly has no verdict."""
    return replace(
        pairing,
        pairs=tuple(
            replace(p, first=_ask(p.first, judge), second=_ask(p.second, judge))
            for p in pairing.pairs
        ),
    )


def _ask(order: Order, judge: Judge) -> Order:
    try:
        winner = judge(dict(order.request)).get("winner")
        verdict = Winner(winner) if isinstance(winner, str) else None
    except Exception:
        verdict = None
    return replace(order, verdict=verdict)


def reconcile(pairing: Pairing) -> Summary:
    """Map each verdict back to an arm and decide each task. Errors are in no other count."""
    wins = {pairing.x: 0, pairing.y: 0}
    ties = disagreed = errors = 0
    for pair in pairing.pairs:
        first, second = _arm(pair.first), _arm(pair.second)
        if pair.first.verdict is None or pair.second.verdict is None:
            errors += 1
        elif first is not None and first == second:
            wins[first] += 1
        else:
            ties += 1
            disagreed += first != second

    complete = len(pairing.pairs) - errors
    # Over complete tasks only: the surviving verdict of a task whose other call failed is left out.
    verdicts = [
        o.verdict
        for p in pairing.pairs
        for o in (p.first, p.second)
        if None not in (p.first.verdict, p.second.verdict) and o.verdict in (Winner.A, Winner.B)
    ]
    return Summary(
        x=pairing.x,
        y=pairing.y,
        wins_x=wins[pairing.x],
        wins_y=wins[pairing.y],
        ties=ties,
        disagreed=disagreed,
        errors=errors,
        complete=complete,
        y_win_rate=wins[pairing.y] / complete if complete else None,
        y_win_interval=stats.wilson(wins[pairing.y], complete),
        swap_agreement=(complete - disagreed) / complete if complete else None,
        slot_a_share=verdicts.count(Winner.A) / len(verdicts) if verdicts else None,
    )


def _arm(order: Order) -> str | None:
    """The arm a verdict names, or None for a tie or no verdict."""
    if order.verdict is Winner.A:
        return order.a
    if order.verdict is Winner.B:
        return order.b
    return None
