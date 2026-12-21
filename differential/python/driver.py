"""Runs a differential case file through the Python implementation.

    uv run python ../differential/python/driver.py cases.json results.json

The result for each case has the shape of the shared vectors' `expected`. A documented caller error
(a limit out of range, a key outside the options) becomes `{"caller_error": true}`. Any other
exception becomes `{"crash": ...}`, which compare.py always reports.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from ed_eval import grounding, math_verify, stats

Json = dict[str, Any]


def run_math_verify(op: str, data: Json) -> Json:
    limits = math_verify.Limits(**data.get("limits", {}))
    relation = math_verify.Relation(data["relation"])
    outcome: math_verify.CheckResult | math_verify.ClaimResult
    if op == "check":
        outcome = math_verify.check(relation, data["given"], data["option"], limits)
    else:
        outcome = math_verify.verify_claim(
            relation,
            data["given"],
            data["options"],
            data["key"],
            stem=data.get("stem"),
            limits=limits,
        )
    return (
        {"status": outcome.status}
        if outcome.reason is None
        else {"status": outcome.status, "reason": outcome.reason}
    )


def run_grounding(op: str, data: Json) -> Json:
    if op == "verify":
        found = grounding.verify(data["source"], data["quote"])
        if found is None:
            return {"found": False}
        first = found.first
        return {
            "found": True,
            "start": first.start,
            "end": first.end,
            "slice": first.text,
            "matched_folded": first.matched_folded,
            "occurrences": found.occurrences,
        }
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


def run_stats(op: str, data: Json) -> Json:
    if op == "wilson":
        interval = stats.wilson(data["successes"], data["trials"])
        return (
            {"invalid": True} if interval is None else {"low": interval.low, "high": interval.high}
        )
    if op == "cohen_kappa":
        kappa = stats.cohen_kappa(data["matrix"])
        return {"undefined": True} if kappa is None else {"kappa": kappa}
    baseline = stats.Runs(data["baseline"]["passes"], data["baseline"]["runs"])
    candidate = stats.Runs(data["candidate"]["passes"], data["candidate"]["runs"])
    if op == "newcombe_difference":
        diff = stats.newcombe_difference(baseline, candidate)
        if diff is None:
            return {"invalid": True}
        return {"difference": diff.difference, "low": diff.low, "high": diff.high}
    return {"verdict": stats.compare(baseline, candidate, data.get("min_runs", 5))}


def run_case(case: Json) -> Json:
    module, op, data = case["module"], case["op"], case["input"]
    try:
        if module == "math_verify":
            return run_math_verify(op, data)
        if module == "grounding":
            return run_grounding(op, data)
        return run_stats(op, data)
    except ValueError as error:
        # `Limits` and `verify_claim` raise ValueError for the two documented caller errors. Nothing
        # else in these modules is documented to, so a ValueError anywhere else is still a crash.
        if module == "math_verify" and ("must be" in str(error) or "is not an index" in str(error)):
            return {"caller_error": True}
        return {"crash": f"ValueError: {error}"[:200]}
    except Exception as error:
        return {"crash": f"{type(error).__name__}: {error}"[:200]}


def main() -> None:
    cases: list[Json] = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    results = {case["id"]: run_case(case) for case in cases}
    Path(sys.argv[2]).write_text(json.dumps(results, ensure_ascii=True), encoding="utf-8")


if __name__ == "__main__":
    main()
