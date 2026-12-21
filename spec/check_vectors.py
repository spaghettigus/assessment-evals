"""Checks the vector files themselves, before any implementation reads them.

A vector file that is malformed, or that repeats a case id, would make every
language's test fail in a different way. This reports the problem once, here.
Standard library only.
"""

import json
import sys
from pathlib import Path

# The operations each module's spec defines. A case with any other `op` is a
# typo in the vector file, not a new operation.
OPERATIONS = {
    "grounding": {"verify", "resolve"},
    "math_verify": {"check", "verify_claim"},
    "stats": {"wilson", "newcombe_difference", "compare", "cohen_kappa"},
}
CASE_KEYS = {"id", "op", "input", "expected", "note"}


def problems_in(path: Path) -> list[str]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        return [f"not valid JSON: {error}"]

    module = data.get("module")
    if module != path.stem:
        return [f"module is {module!r}, expected {path.stem!r}"]
    if module not in OPERATIONS:
        return [f"no operations are registered for module {module!r}"]
    if data.get("version") != 1:
        return [f"version is {data.get('version')!r}, expected 1"]

    found: list[str] = []
    seen: set[str] = set()
    for index, case in enumerate(data.get("cases", [])):
        label = case.get("id", f"case {index}")
        if set(case) != CASE_KEYS:
            found.append(f"{label}: keys are {sorted(case)}, expected {sorted(CASE_KEYS)}")
            continue
        if label in seen:
            found.append(f"{label}: id is used more than once")
        seen.add(label)
        if case["op"] not in OPERATIONS[module]:
            found.append(f"{label}: unknown op {case['op']!r}")
        if not case["note"].strip():
            found.append(f"{label}: note is empty")
    if not seen:
        found.append("no cases")
    return found


def main() -> int:
    directory = Path(__file__).parent / "test-vectors"
    paths = sorted(directory.glob("*.json"))
    if not paths:
        print(f"no vector files in {directory}")
        return 1

    failed = False
    for path in paths:
        found = problems_in(path)
        if found:
            failed = True
            for problem in found:
                print(f"{path.name}: {problem}")
        else:
            count = len(json.loads(path.read_text(encoding="utf-8"))["cases"])
            print(f"{path.name}: {count} cases")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
