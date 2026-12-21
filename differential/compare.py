"""Compares what every language answered for the same generated cases. Exits 1 on any problem.

    python3 compare.py cases.json RESULTS_DIR [--seed N] [--show N]

RESULTS_DIR holds `<language>.json`, each a map from case id to result. Floats are equal within
1e-9, as the spec says, and everything else must be identical. Four things fail the run, none of
which is a disagreement between two answers: a crash in any language (even if all of them crash),
a missing result for a case the language should cover, a difference on a case the spec does not
permit, and a post-Unicode-15 letter anywhere but the cases built for it.

Two differences are permitted, and each is counted and shown:

- On a `post15` case, a language whose Unicode data predates the letter may class it differently.
  Only the two outcomes a classification can produce are allowed.
- On a `noise` or `mutant` case, which may carry two faults at once, the spec lets an
  implementation report either fault when both are in the same reading step.
"""

from __future__ import annotations

import argparse
import json
import sys
import textwrap
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

from common import POST15

Json = Any

# Which language implements which module. A language is never asked for the others.
IMPLEMENTS = {
    "rust": {"math_verify", "grounding"},
    "python": {"math_verify", "grounding", "stats"},
    "typescript": {"math_verify", "grounding", "stats"},
    "dart": {"grounding", "stats"},
}
FLOAT_FIELDS = {"low", "high", "difference", "kappa"}
TOLERANCE = 1e-9

# The spec's reading order: when a string has two faults in the same step, either reason may be
# reported (spec/math_verify.md, "Reading order"). Step 4 is parsing and step 5 is evaluation.
SAME_STEP = [
    {"unreadable", "ambiguous_division", "limit:depth", "limit:exponent"},
    {
        "division_by_variable",
        "division_by_zero",
        "limit:number_bits",
        "limit:degree",
        "limit:terms",
    },
]
POST15_TEXT = {chr(cp) for cp in POST15}


def equal(a: Json, b: Json, key: str = "") -> bool:
    """Floats within the tolerance by field name; everything else exactly, with types."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(equal(a[k], b[k], k) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(equal(x, y, key) for x, y in zip(a, b, strict=True))
    if key in FLOAT_FIELDS and _is_number(a) and _is_number(b):
        return abs(float(a) - float(b)) <= TOLERANCE
    return type(a) is type(b) and a == b


def _is_number(value: Json) -> bool:
    return isinstance(value, int | float) and not isinstance(value, bool)


def clusters(answers: dict[str, Json]) -> list[tuple[list[str], Json]]:
    """Groups languages whose answers are equal. One group means they agree."""
    groups: list[tuple[list[str], Json]] = []
    for language, answer in answers.items():
        for names, sample in groups:
            if equal(sample, answer):
                names.append(language)
                break
        else:
            groups.append(([language], answer))
    return groups


def permitted(family: str, groups: list[tuple[list[str], Json]]) -> str | None:
    """Why a disagreement is allowed, or None when it is not."""
    answers = [answer for _, answer in groups]
    if family == "post15":
        # `a` + letter, quoted as `a`: the letter is a word character (no match) or it is not.
        shapes = [
            a.get("found") is False or (a.get("found") is True and a.get("start") in (0, 1))
            for a in answers
        ]
        return "post-Unicode-15 letter" if all(shapes) else None
    if (family.endswith("noise") or family == "mutant") and all(
        a.get("status") == "skipped" for a in answers
    ):
        reasons = {a.get("reason") for a in answers}
        if any(reasons <= step for step in SAME_STEP):
            return "two faults in one reading step"
    return None


def strings_in(value: Json) -> list[str]:
    if isinstance(value, str):
        return [value]
    if isinstance(value, list):
        return [s for v in value for s in strings_in(v)]
    if isinstance(value, dict):
        return [s for v in value.values() for s in strings_in(v)]
    return []


def label(case: dict[str, Json], result: Json) -> str:
    """One short name for an outcome, for the summary."""
    if "caller_error" in result:
        return "caller error"
    if "status" in result:
        reason = f":{result['reason']}" if "reason" in result else ""
        return f"{result['status']}{reason}"
    if "found" in result:
        return "found" if result["found"] else "not found"
    if "verdict" in result:
        return str(result["verdict"])
    if "invalid" in result or "undefined" in result:
        return "undefined" if case["op"] == "cohen_kappa" else "invalid"
    return "valid"


def summarise(rows: dict[str, list[tuple[dict[str, Json], Json]]]) -> list[str]:
    lines: list[str] = []
    for name in sorted(rows):
        entries = rows[name]
        counts = Counter(label(case, result) for case, result in entries)
        lines.append(f"{name}: {len(entries)} cases")
        by_status: dict[str, list[str]] = defaultdict(list)
        for key, n in sorted(counts.items(), key=lambda kv: -kv[1]):
            head, _, reason = key.partition(":")
            by_status[head].append(f"{reason} {n}" if reason else str(n))
        parts = []
        for head in sorted(
            by_status, key=lambda h: -sum(counts[k] for k in counts if k.partition(":")[0] == h)
        ):
            total = sum(n for k, n in counts.items() if k.partition(":")[0] == head)
            detail = by_status[head]
            parts.append(
                f"{head} {total}"
                + (f" ({', '.join(detail)})" if any(" " in d for d in detail) else "")
            )
        lines += textwrap.wrap(
            "; ".join(parts), width=104, initial_indent="    ", subsequent_indent="      "
        )
        if name == "grounding.verify":
            folded = sum(1 for _, r in entries if r.get("matched_folded"))
            many = sum(1 for _, r in entries if r.get("occurrences", 0) > 1)
            lines.append(
                f"    of the found: {folded} matched after folding, {many} occur more than once"
            )
        if name == "grounding.resolve":
            anchors = sum(len(r.get("anchors", [])) for _, r in entries)
            dropped = Counter(d["reason"] for _, r in entries for d in r.get("dropped", []))
            lines.append(
                f"    {anchors} anchors accepted; dropped: "
                + ", ".join(f"{k} {v}" for k, v in dropped.most_common())
            )
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("cases", type=Path)
    parser.add_argument("results", type=Path)
    parser.add_argument("--seed", type=int)
    parser.add_argument(
        "--show", type=int, default=12, help="how many disagreements to print in full"
    )
    args = parser.parse_args()

    cases: list[dict[str, Json]] = json.loads(args.cases.read_text(encoding="utf-8"))
    results: dict[str, dict[str, Json]] = {}
    for language in IMPLEMENTS:
        path = args.results / f"{language}.json"
        if not path.exists():
            print(f"FAIL: no result file for {language}: {path}")
            return 1
        results[language] = json.loads(path.read_text(encoding="utf-8"))

    problems: list[str] = []
    disagreements: list[str] = []
    by_family: Counter[str] = Counter()
    crashes: dict[tuple[str, str], list[str]] = defaultdict(list)
    allowed: Counter[str] = Counter()
    allowed_examples: dict[str, str] = {}
    missing: Counter[str] = Counter()
    rows: dict[str, list[tuple[dict[str, Json], Json]]] = defaultdict(list)

    for case in cases:
        family = case["id"].split(".", 2)[2]
        module = case["module"]
        answers: dict[str, Json] = {}
        for language, covers in IMPLEMENTS.items():
            if module not in covers:
                continue
            answer = results[language].get(case["id"])
            if answer is None:
                missing[language] += 1
            elif "crash" in answer:
                crashes[(language, answer["crash"])].append(case["id"])
            else:
                answers[language] = answer
        if family != "post15" and any(
            POST15_TEXT.intersection(s) for s in strings_in(case["input"])
        ):
            problems.append(f"{case['id']}: a post-Unicode-15 letter outside the permitted cases")
        if len(answers) < 2:
            continue
        groups = clusters(answers)
        first = groups[0][1]
        rows[f"{module}.{case['op']}"].append((case, first))
        if len(groups) == 1:
            continue
        why = permitted(family, groups)
        if why:
            allowed[why] += 1
            allowed_examples.setdefault(why, case["id"])
            continue
        by_family[f"{module}.{case['op']}.{family}"] += 1
        shown = json.dumps(case["input"], ensure_ascii=True)
        if len(shown) > 300:
            shown = shown[:300] + "..."
        text = [f"  {case['id']}", f"    input: {shown}"]
        for names, answer in groups:
            text.append(f"    {','.join(names)}: {json.dumps(answer, ensure_ascii=True)[:300]}")
        disagreements.append("\n".join(text))

    seed = f" seed {args.seed}" if args.seed is not None else ""
    print(f"differential{seed}: {len(cases)} cases")
    print("results: " + ", ".join(f"{language} {len(r)}" for language, r in results.items()))
    print()
    print("\n".join(summarise(rows)))
    print()
    for why, n in allowed.items():
        print(f"permitted difference, {why}: {n} cases (for example {allowed_examples[why]})")

    failed = bool(problems or disagreements or crashes or missing)
    for (language, message), ids in sorted(crashes.items()):
        print(f"CRASH {language}: {len(ids)} cases, first {ids[0]}: {message}")
    for language, n in missing.items():
        print(f"MISSING {language}: no result for {n} cases it should cover")
    for problem in problems[:10]:
        print(f"PROBLEM {problem}")
    if disagreements:
        print(
            f"\n{len(disagreements)} disagreements; by family: "
            + ", ".join(f"{k} {v}" for k, v in by_family.most_common())
        )
        print("\n".join(disagreements[: args.show]))
        if len(disagreements) > args.show:
            rest = len(disagreements) - args.show
            print(f"  ... and {rest} more (--show {len(disagreements)} prints all)")
    print()
    exceptions = f", apart from {n} permitted differences" if (n := allowed.total()) else ""
    print("FAIL" if failed else f"OK: the languages agree on all {len(cases)} cases{exceptions}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
