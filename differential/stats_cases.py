"""Cases for stats, including pairs whose verdict sits on the spec's 1e-12 margin."""

from __future__ import annotations

import json
import random
from itertools import product as cross
from math import sqrt

from common import Input, Item

# ---------------------------------------------------------------------------------------------
# stats
# ---------------------------------------------------------------------------------------------

Z = 1.959963984540054


def _wilson(s: int, n: int) -> tuple[float, float]:
    p, z2 = s / n, Z * Z
    den = 1 + z2 / n
    center = (p + z2 / (2 * n)) / den
    half = Z * sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / den
    return (0.0 if s == 0 else max(0.0, center - half), 1.0 if s == n else min(1.0, center + half))


def boundary_pairs() -> list[Input]:
    """Pairs whose interval ends within 1e-6 of zero, where the spec's 1e-12 margin decides.

    This is a search for inputs, not a second implementation to compare against.
    """
    found: list[Input] = []
    for n1, n2 in cross(range(1, 13), repeat=2):
        for s1, s2 in cross(range(n1 + 1), range(n2 + 1)):
            (l1, u1), (l2, u2) = _wilson(s1, n1), _wilson(s2, n2)
            p1, p2 = s1 / n1, s2 / n2
            d = p2 - p1
            low = d - sqrt((p2 - l2) ** 2 + (u1 - p1) ** 2)
            high = d + sqrt((u2 - p2) ** 2 + (p1 - l1) ** 2)
            if min(abs(low), abs(high)) < 1e-6:
                found.append(
                    {
                        "baseline": {"passes": s1, "runs": n1},
                        "candidate": {"passes": s2, "runs": n2},
                    }
                )
    return found


def _runs(rng: random.Random) -> Input:
    """Run counts: mostly small and valid, with the invalid ones the spec names now and then."""
    n = rng.choice([1, 2, 3, 4, 5, 5, 6, 8, 10, 12, 20, 30, 50, 200, 10**6, 10**9])
    s = rng.randint(0, n)
    roll = rng.random()
    if roll < 0.04:
        n = 0
    elif roll < 0.07:
        s = n + 1
    elif roll < 0.1:
        s = -1
    elif roll < 0.3:
        s = rng.choice([0, n])
    return {"passes": s, "runs": n}


def _kappa_matrix(rng: random.Random) -> list[list[int]]:
    size = rng.choice([1, 2, 2, 3, 3, 4, 5])
    scale = rng.choice([3, 20, 1000, 10**9, 10**12, 2**53 // 8])
    matrix = [[rng.randint(0, scale) for _ in range(size)] for _ in range(size)]
    roll = rng.random()
    if roll < 0.1:  # one cell only: both raters used one category
        matrix = [[0] * size for _ in range(size)]
        matrix[rng.randrange(size)][rng.randrange(size)] = rng.choice([1, 7, scale])
    elif (
        roll < 0.35
    ):  # near-perfect agreement on one category: where subtracting rates loses digits
        matrix = [[rng.randint(0, 3) for _ in range(size)] for _ in range(size)]
        k = rng.randrange(size)
        matrix[k][k] = rng.choice([10**7, 10**9, 10**12, 10**15, 2**53 - 1])
    elif roll < 0.45:
        for i in range(size):
            matrix[i][i] = scale * 1000 if scale < 10**9 else scale
    elif roll < 0.5:
        matrix[0][0] = -1
    elif roll < 0.56:
        matrix.append([1] * size)
    elif roll < 0.6:
        matrix = [row[: max(size - 1, 0)] for row in matrix]
    elif roll < 0.63:
        matrix = []
    return matrix


def stats_item(rng: random.Random, boundary: list[Input]) -> Item:
    kind = rng.choice(["wilson", "newcombe_difference", "compare", "compare", "cohen_kappa"])
    if kind == "wilson":
        n = rng.choice([0, 1, 2, 3, 5, 10, 20, 100, 10**4, 10**9, 10**15])
        s = rng.choice([0, n, rng.randint(0, n), max(n - 1, 0), 1, n + 1, -1])
        return ("wilson", "stats", "wilson", {"successes": s, "trials": n})
    if kind == "newcombe_difference":
        return ("newcombe", "stats", kind, {"baseline": _runs(rng), "candidate": _runs(rng)})
    if kind == "compare":
        inp: Input = (
            json.loads(json.dumps(rng.choice(boundary)))
            if boundary and rng.random() < 0.3
            else {"baseline": _runs(rng), "candidate": _runs(rng)}
        )
        if rng.random() < 0.6:
            # A minimum at or next to a side's runs is where `<` and `<=` differ.
            near = [inp["baseline"]["runs"], inp["candidate"]["runs"]]
            inp["min_runs"] = max(rng.choice(near) + rng.choice([-1, 0, 0, 1]), 0)
        return ("compare", "stats", kind, inp)
    return ("kappa", "stats", "cohen_kappa", {"matrix": _kappa_matrix(rng)})
