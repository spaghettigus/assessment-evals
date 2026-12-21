"""Writes the inputs for the differential test: seeded, deterministic, one JSON file.

    python3 generate.py --seed 1 --count 10000 --out cases.json

The same seed and count give the same bytes. A case is `{id, module, op, input}` with the input
shaped like the shared vectors. The id is `<number>:<module>.<op>.<family>`, and compare.py reads
two families from it: `post15` (a letter added after Unicode 15) and `noise` (a string cut about
at random, which may carry two faults at once).

Standard library only. The arithmetic here builds inputs that are related by construction; it
never decides what an implementation should answer.
"""

from __future__ import annotations

import argparse
import json
import random
from collections.abc import Callable
from pathlib import Path
from typing import Any

from common import Input, Item, Json
from grounding_cases import (
    grounding_ellipsis,
    grounding_resolve,
    grounding_soup,
    grounding_stress,
    grounding_verify,
    post15_cases,
    retype,
)
from math_cases import RELATIONS, math_check, math_claim, math_fuzz, math_order, noisy
from stats_cases import boundary_pairs, stats_item

VECTORS = Path(__file__).resolve().parent.parent / "spec" / "test-vectors"

# ---------------------------------------------------------------------------------------------
# Mutating the shared vectors
# ---------------------------------------------------------------------------------------------


def mutate(rng: random.Random, value: Json) -> Json:
    """Copy `value` with one leaf changed. Types stay, so a mutant is still a legal call."""
    leaves = _leaves(value, ())
    path = rng.choice(leaves) if leaves else ()
    return _edit(rng, json.loads(json.dumps(value)), path)


def _leaves(value: Json, path: tuple[Any, ...]) -> list[tuple[Any, ...]]:
    if isinstance(value, dict):
        return [p for k, v in value.items() for p in _leaves(v, (*path, k))]
    if isinstance(value, list):
        return [path, *[p for i, v in enumerate(value) for p in _leaves(v, (*path, i))]]
    return [path]


def _edit(rng: random.Random, root: Json, path: tuple[Any, ...]) -> Json:
    if not path:
        return root
    parent = root
    for step in path[:-1]:
        parent = parent[step]
    last = path[-1]
    old = parent[last]
    if isinstance(old, bool):
        return root
    if last == "relation":
        parent[last] = rng.choice(RELATIONS)
    elif isinstance(old, str):
        parent[last] = noisy(rng, old) if rng.random() < 0.6 else _retext(rng, old)
    elif isinstance(old, int):
        parent[last] = rng.choice(
            [old + 1, old - 1, old + 1, 0, old * 2, abs(old)] + ([-1] if last == "key" else [])
        )
    elif isinstance(old, list) and old:
        i = rng.randrange(len(old))
        roll = rng.randrange(3)
        if roll == 0 and len(old) > 1 and last != "matrix":
            old.pop(i)
        elif roll == 1:
            old.insert(i, json.loads(json.dumps(old[i])))
        else:
            j = rng.randrange(len(old))
            old[i], old[j] = old[j], old[i]
    return root


def _retext(rng: random.Random, text: str) -> str:
    """Respell with typography, which for grounding stays a quotation and for algebra does not."""
    return (
        retype(rng, text)
        if rng.random() < 0.7
        else text.upper()
        if rng.random() < 0.5
        else " " + text
    )


def vector_cases() -> list[tuple[str, str, Input]]:
    out = []
    for name in ("math_verify", "grounding", "stats"):
        document = json.loads((VECTORS / f"{name}.json").read_text(encoding="utf-8"))
        out += [(name, case["op"], case["input"]) for case in document["cases"]]
    return out


# ---------------------------------------------------------------------------------------------


def build(seed: int, count: int) -> list[dict[str, Json]]:
    rng = random.Random(seed)
    items: list[Item] = post15_cases()
    boundary = boundary_pairs()
    vectors = vector_cases()
    makers: list[tuple[int, Callable[[], Item]]] = [
        (30, lambda: math_check(rng)),
        (14, lambda: math_claim(rng)),
        (4, lambda: math_fuzz(rng)),
        (3, lambda: math_order(rng)),
        (24, lambda: grounding_verify(rng)),
        (9, lambda: grounding_resolve(rng)),
        (1, lambda: grounding_stress(rng)),
        (10, lambda: grounding_soup(rng)),
        (4, lambda: grounding_ellipsis(rng)),
        (20, lambda: stats_item(rng, boundary)),
        (8, lambda: _mutant(rng, vectors)),
    ]
    weights = [w for w, _ in makers]
    while len(items) < count:
        _, make = rng.choices(makers, weights)[0]
        items.append(make())
    rng.shuffle(items)
    return [
        {"id": f"{n:05d}:{module}.{op}.{family}", "module": module, "op": op, "input": inp}
        for n, (family, module, op, inp) in enumerate(items)
    ]


def _mutant(rng: random.Random, vectors: list[tuple[str, str, Input]]) -> Item:
    module, op, inp = rng.choice(vectors)
    return ("mutant", module, op, mutate(rng, inp))


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=10000)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    cases = build(args.seed, args.count)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        json.dumps(cases, ensure_ascii=True, separators=(",", ":")) + "\n", encoding="utf-8"
    )
    print(f"wrote {len(cases)} cases to {args.out}")


if __name__ == "__main__":
    main()
