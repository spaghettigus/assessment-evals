"""Runs every case in the shared vector files against the Python implementation."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from ed_eval import grounding, math_verify, stats

VECTOR_DIR = Path(__file__).resolve().parents[2] / "spec" / "test-vectors"
TOLERANCE = 1e-9

Json = dict[str, Any]


def _load(name: str) -> list[Json]:
    document = json.loads((VECTOR_DIR / f"{name}.json").read_text(encoding="utf-8"))
    assert document["module"] == name
    cases: list[Json] = document["cases"]
    return cases


# --- math_verify ---------------------------------------------------------------------------


def _limits(raw: Json | None) -> math_verify.Limits:
    return math_verify.Limits(**(raw or {}))


def _status_dict(status: str, reason: str | None) -> Json:
    return {"status": status} if reason is None else {"status": status, "reason": reason}


def _run_check(data: Json) -> Json:
    result = math_verify.check(
        math_verify.Relation(data["relation"]),
        data["given"],
        data["option"],
        _limits(data.get("limits")),
    )
    return _status_dict(result.status, result.reason)


def _run_verify_claim(data: Json) -> Json:
    result = math_verify.verify_claim(
        math_verify.Relation(data["relation"]),
        data["given"],
        data["options"],
        data["key"],
        stem=data.get("stem"),
        limits=_limits(data.get("limits")),
    )
    return _status_dict(result.status, result.reason)


# --- grounding -----------------------------------------------------------------------------


def _run_verify(data: Json) -> Json:
    found = grounding.verify(data["source"], data["quote"])
    if found is None:
        return {"found": False}
    return {
        "found": True,
        "start": found.first.start,
        "end": found.first.end,
        "slice": found.first.text,
        "matched_folded": found.first.matched_folded,
        "occurrences": found.occurrences,
    }


def _run_resolve(data: Json) -> Json:
    targets = [grounding.Target(t["quote"], t.get("occurrence")) for t in data["targets"]]
    limits = grounding.ResolveLimits(**data["limits"]) if "limits" in data else None
    resolution = grounding.resolve(data["source"], targets, limits)
    return {
        "content_hash": resolution.content_hash,
        "anchors": [
            {
                "target": a.target,
                "start": a.start,
                "end": a.end,
                "slice": a.text,
                "matched_folded": a.matched_folded,
            }
            for a in resolution.anchors
        ],
        "dropped": [{"target": d.target, "reason": d.reason} for d in resolution.dropped],
    }


# --- stats ---------------------------------------------------------------------------------


def _runs(raw: Json) -> stats.Runs:
    return stats.Runs(raw["passes"], raw["runs"])


def _run_wilson(data: Json) -> Json:
    interval = stats.wilson(data["successes"], data["trials"])
    return {"invalid": True} if interval is None else {"low": interval.low, "high": interval.high}


def _run_newcombe(data: Json) -> Json:
    diff = stats.newcombe_difference(_runs(data["baseline"]), _runs(data["candidate"]))
    if diff is None:
        return {"invalid": True}
    return {"difference": diff.difference, "low": diff.low, "high": diff.high}


def _run_compare(data: Json) -> Json:
    verdict = stats.compare(
        _runs(data["baseline"]), _runs(data["candidate"]), data.get("min_runs", 5)
    )
    return {"verdict": verdict}


def _run_kappa(data: Json) -> Json:
    kappa = stats.cohen_kappa(data["matrix"])
    return {"undefined": True} if kappa is None else {"kappa": kappa}


OPERATIONS: dict[str, dict[str, Callable[[Json], Json]]] = {
    "math_verify": {"check": _run_check, "verify_claim": _run_verify_claim},
    "grounding": {"verify": _run_verify, "resolve": _run_resolve},
    "stats": {
        "wilson": _run_wilson,
        "newcombe_difference": _run_newcombe,
        "compare": _run_compare,
        "cohen_kappa": _run_kappa,
    },
}


def run_case(module: str, case: Json) -> Json:
    """Run one case. An unknown `op` fails loudly so a new case cannot be skipped silently."""
    try:
        operation = OPERATIONS[module][case["op"]]
    except KeyError:
        pytest.fail(f"{module}: unknown op {case['op']!r} in case {case['id']!r}")
    return operation(case["input"])


def differences(expected: object, actual: object, path: str = "") -> list[str]:
    """Describe where `actual` departs from `expected`. Floats match within the tolerance."""
    here = path or "<root>"
    if isinstance(expected, dict) and isinstance(actual, dict):
        found = [f"{path}.{k}: unexpected field" for k in actual.keys() - expected.keys()]
        found += [f"{path}.{k}: missing field" for k in expected.keys() - actual.keys()]
        for key in expected.keys() & actual.keys():
            found += differences(expected[key], actual[key], f"{path}.{key}")
        return found
    if isinstance(expected, list) and isinstance(actual, list):
        if len(expected) != len(actual):
            return [f"{here}: expected {len(expected)} items, got {len(actual)}"]
        return [
            d
            for i, (e, a) in enumerate(zip(expected, actual, strict=True))
            for d in differences(e, a, f"{path}[{i}]")
        ]
    is_float = isinstance(expected, float) and not isinstance(expected, bool)
    if is_float and isinstance(actual, float):
        return [] if abs(expected - actual) <= TOLERANCE else [f"{here}: {expected} != {actual}"]
    if type(expected) is not type(actual) or expected != actual:
        return [f"{here}: expected {expected!r}, got {actual!r}"]
    return []


def _params() -> list[Any]:
    return [
        pytest.param(module, case, id=f"{module}:{case['id']}")
        for module in OPERATIONS
        for case in _load(module)
    ]


@pytest.mark.parametrize(("module", "case"), _params())
def test_vector(module: str, case: Json) -> None:
    actual = run_case(module, case)
    problems = differences(case["expected"], json.loads(json.dumps(actual)))
    assert not problems, f"case {case['id']}: " + "; ".join(problems)


def test_case_ids_are_unique() -> None:
    for module in OPERATIONS:
        ids = [case["id"] for case in _load(module)]
        assert len(ids) == len(set(ids))


def test_unknown_op_fails() -> None:
    with pytest.raises(pytest.fail.Exception):
        run_case("stats", {"id": "made-up", "op": "no_such_op", "input": {}})


def test_comparison_rejects_extra_fields_and_large_float_gaps() -> None:
    assert differences({"a": 1}, {"a": 1, "b": 2}) == [".b: unexpected field"]
    assert differences({"a": 1.0}, {"a": 1.0 + 1e-6}) != []
    assert differences({"a": 1.0}, {"a": 1.0 + 1e-12}) == []
    assert differences({"a": True}, {"a": 1}) != []
