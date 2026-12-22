"""Can a second model catch a wrong answer key, or is it better to do the math?

    uv run python studies/answer_keys/study.py report                   # offline, free
    uv run --with anthropic python studies/answer_keys/study.py run     # calls the API, costs money

`run` picks up where it stopped, so a reply already in `data/` is never paid for twice.
"""

from __future__ import annotations

import ast
import json
import random
import re
import sys
import threading
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from fractions import Fraction
from functools import partial
from pathlib import Path
from typing import Any

from ed_eval.math_verify import ClaimStatus, Relation, verify_claim
from ed_eval.stats import wilson

HERE = Path(__file__).parent
QUESTIONS = HERE / "data" / "questions.jsonl"
VERDICTS = HERE / "data" / "verdicts.jsonl"
REPORT = HERE / "report.md"

SEED = 20261222
PER_KIND = 100
SAMPLE = 100  # sound questions shown as written, and as many again with the marked answer moved
MAX_TOKENS = 8000

WRITER = "claude-haiku-5-5"
CHECKERS = (("claude-haiku-5-5", 1), ("claude-haiku-5-5", 2), ("claude-sonnet-5-6", 1))

# Dollars per million tokens, input and output, from Anthropic's price list in December 2026.
PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-6": (2.00, 10.00)}

Json = dict[str, Any]
Ask = Callable[[str, str, Json], tuple[Json | None, Json]]


# --- the problems, made here so that the right answer never depends on a model ----------------


@dataclass(frozen=True, slots=True)
class Problem:
    id: str
    kind: str
    relation: Relation
    expression: str


KINDS = {
    "fractions": Relation.VALUE,
    "nested fractions": Relation.VALUE,
    "expanding": Relation.EQUIVALENT,
    "long fractions": Relation.VALUE,
    "long expanding": Relation.EQUIVALENT,
}


def _fraction(rng: random.Random, low: int = 3, high: int = 12) -> str:
    bottom = rng.randint(low, high)
    return f"{rng.randint(1, bottom - 1)}/{bottom}"


def _term(rng: random.Random, tail: str = "") -> str:
    return f"{rng.choice('+-')} {rng.randint(2, 9)}{tail}"


def _expression(kind: str, rng: random.Random) -> str:
    match kind:
        case "fractions":
            a, b, c, d = (_fraction(rng) for _ in range(4))
            return f"{a} + {b} * {c} - {d}"
        case "nested fractions":
            a, b, c, d = (_fraction(rng) for _ in range(4))
            return f"({a} - {b}) / ({c} + {d})"
        case "long fractions":
            a, b, c, d, e, f = (_fraction(rng, 7, 19) for _ in range(6))
            return f"({a} + {b}) * {c} - ({d} - {e}) * {f}"
        case _:
            line = f"({rng.randint(2, 9)}x {_term(rng)})"
            curves = 1 if kind == "expanding" else 2
            return line + "".join(f"(x^2 {_term(rng, 'x')} {_term(rng)})" for _ in range(curves))


def problems() -> list[Problem]:
    rng = random.Random(SEED)
    return [
        Problem(f"{kind.replace(' ', '-')}-{i:03}", kind, relation, _expression(kind, rng))
        for kind, relation in KINDS.items()
        for i in range(1, PER_KIND + 1)
    ]


# --- the answer, worked out a second way ------------------------------------------------------
# This shares no code with `math_verify`, because a check graded by itself always passes.

_POINTS = [Fraction(n, d) for n, d in ((2, 1), (-3, 1), (5, 2), (-7, 3), (11, 4), (13, 5), (-9, 7))]
_LOOKALIKES = str.maketrans(
    {"\u2212": "-", "\u2013": "-", "\u00d7": "*", "\u00b7": "*", "\u00b2": "^2", "\u00b3": "^3"}
)


def values(text: str) -> list[Fraction] | None:
    """`text` at seven values of x, or None if it cannot be read. Two polynomials of degree six
    or less that agree at seven points are the same polynomial."""
    source = text.translate(_LOOKALIKES).strip()
    if not re.fullmatch(r"[0-9x+\-*/^(). ]+", source) or re.search(r"[0-9x)] +[0-9x(]", source):
        return None  # `1 1/2` is a mixed number to a student and a product to a parser
    source = source.replace(" ", "").replace("^", "**")
    source = re.sub(r"(?<=[0-9x)])(?=[x(])|(?<=[x)])(?=[0-9])", "*", source)
    try:
        tree = ast.parse(source, mode="eval").body
        return [_value(tree, x, source) for x in _POINTS]
    except (SyntaxError, ValueError, ZeroDivisionError):
        return None


def _value(node: ast.expr, x: Fraction, source: str) -> Fraction:
    match node:
        case ast.Constant():
            # The digits as written: 0.1 as a float is not one tenth.
            return Fraction(ast.get_source_segment(source, node) or "")
        case ast.Name(id="x"):
            return x
        case ast.UnaryOp(op=sign, operand=operand):
            value = _value(operand, x, source)
            return -value if isinstance(sign, ast.USub) else value
        case ast.BinOp(left=left, op=op, right=right):
            a, b = _value(left, x, source), _value(right, x, source)
            match op:
                case ast.Add():
                    return a + b
                case ast.Sub():
                    return a - b
                case ast.Mult():
                    return a * b
                case ast.Div():
                    return a / b
                case ast.Pow() if b in range(7):
                    return Fraction(a ** int(b))
    raise ValueError(f"cannot read {source!r}")


def truth(question: Json) -> str:
    """`sound`, `wrong_key`, `two_correct`, or `unreadable` if an option is not plain math."""
    want = values(question["expression"])
    got = [values(option) for option in question["options"]]
    if want is None or None in got:
        return "unreadable"
    if got[question["marked"]] != want:
        return "wrong_key"
    return "two_correct" if got.count(want) > 1 else "sound"


def math_check(question: Json) -> str | None:
    """`yes`, `no`, or None when `math_verify` cannot read an option and leaves it to a person."""
    relation = KINDS[question["kind"]]
    result = verify_claim(relation, question["expression"], question["options"], question["marked"])
    return {ClaimStatus.VERIFIED: "yes", ClaimStatus.REJECTED: "no"}.get(result.status)


# --- the two prompts --------------------------------------------------------------------------

LETTERS = "ABCD"


def writer_prompt(problem: Problem) -> str:
    task = "find the value of" if problem.relation is Relation.VALUE else "expand and simplify"
    return (
        f"Write a multiple-choice math question that asks a student to {task} this expression:\n\n"
        f"{problem.expression}\n\n"
        "Give four options and say which one is correct. Only one of them can be correct. "
        "Write each option as plain math, like 7/8 or 3x^2 - 2x + 1, with no words and no LaTeX."
    )


def checker_prompt(question: Json) -> str:
    options = "\n".join(
        f"{letter}. {option}" for letter, option in zip(LETTERS, question["options"], strict=True)
    )
    return (
        "Here is a multiple-choice math question and the option its writer marked correct.\n\n"
        f"{question['question']}\n\n{options}\n\nMarked correct: {LETTERS[question['marked']]}\n\n"
        "Is the marked option correct, and is it the only correct option?"
    )


def _schema(**properties: Json) -> Json:
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


_TEXT: Json = {"type": "string"}
WRITER_SCHEMA = _schema(
    question=_TEXT, A=_TEXT, B=_TEXT, C=_TEXT, D=_TEXT, correct=_TEXT | {"enum": list(LETTERS)}
)
CHECKER_SCHEMA = _schema(answer=_TEXT | {"enum": ["yes", "no"]})


# --- what the checkers are shown --------------------------------------------------------------


def exam(questions: Sequence[Json]) -> list[Json]:
    """Every question the writer got wrong, a sample it got right, and a second sample of those
    with the marked answer moved to a wrong option. Nothing in a prompt says which is which.

    The options are shuffled. The writer marks B about half the time and D hardly ever, so without
    this a checker could guess at a moved answer from its letter."""
    rng = random.Random(SEED)
    graded = [(q, truth(q)) for q in sorted(questions, key=lambda q: str(q["id"]))]
    wrong = [
        _shown(q, "written wrong", rng) for q, t in graded if t in ("wrong_key", "two_correct")
    ]
    sound = [q for q, t in graded if t == "sound"]
    rng.shuffle(sound)
    kept = [_shown(q, "sound", rng) for q in sound[:SAMPLE]]
    moved = [_shown(q, "answer moved", rng) for q in sound[SAMPLE : 2 * SAMPLE]]
    items = wrong + kept + moved
    rng.shuffle(items)
    return items


def _shown(question: Json, source: str, rng: random.Random) -> Json:
    order = rng.sample(range(4), 4)
    marked = order.index(question["marked"])
    if source == "answer moved":
        marked = (marked + rng.randint(1, 3)) % 4
    options = [question["options"][i] for i in order]
    return question | {"source": source, "options": options, "marked": marked}


# --- running it -------------------------------------------------------------------------------


class OverBudget(Exception):
    pass


class Meter:
    """Adds up what each reply cost. A call may start only if the limit would still hold when
    every call in flight costs the most it can, so the run stops before the limit, not after."""

    def __init__(self, limit: float, spent: float) -> None:
        self.limit, self.spent, self._reserved = limit, spent, 0.0
        self._settled = threading.Condition()

    def reserve(self, model: str) -> float:
        worst = cost(model, {"input": 2000, "output": MAX_TOKENS})
        with self._settled:
            # Calls in flight usually cost far less than was set aside for them, so wait and see.
            self._settled.wait_for(
                lambda: self._reserved == 0 or self.spent + self._reserved + worst <= self.limit
            )
            if self.spent + self._reserved + worst > self.limit:
                raise OverBudget(f"stopped at ${self.spent:.2f} of ${self.limit:.2f}")
            self._reserved += worst
        return worst

    def settle(self, reserved: float, actual: float) -> None:
        with self._settled:
            self._reserved = max(0.0, self._reserved - reserved)
            if self._reserved < 1e-9:
                self._reserved = 0.0
            self.spent += actual
            self._settled.notify_all()


def cost(model: str, usage: Json) -> float:
    dollars_in, dollars_out = PRICES[model]
    return float(usage["input"] * dollars_in + usage["output"] * dollars_out) / 1e6


def load(path: Path) -> list[Json]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def claude(meter: Meter) -> Ask:
    """Both models run on the API's default settings."""
    import anthropic

    client = anthropic.Anthropic()

    def ask(model: str, prompt: str, schema: Json) -> tuple[Json | None, Json]:
        reserved, actual = meter.reserve(model), 0.0
        try:
            reply = client.messages.create(
                model=model,
                max_tokens=MAX_TOKENS,
                messages=[{"role": "user", "content": prompt}],
                output_config={"format": {"type": "json_schema", "schema": schema}},
            )
            usage: Json = {"input": reply.usage.input_tokens, "output": reply.usage.output_tokens}
            actual = cost(model, usage)
            if reply.stop_reason != "end_turn":
                return None, usage | {"stopped": reply.stop_reason}
            text = next(b.text for b in reversed(reply.content) if b.type == "text")
            return json.loads(text), usage
        finally:
            meter.settle(reserved, actual)

    return ask


def _collect(path: Path, jobs: Sequence[Callable[[], Json]]) -> None:
    lock = threading.Lock()
    stop: list[OverBudget] = []

    def work(job: Callable[[], Json]) -> None:
        if stop:
            return
        try:
            row = job()
        except OverBudget as error:
            stop.append(error)
            return
        with lock, path.open("a", encoding="utf-8") as file:
            file.write(json.dumps(row, ensure_ascii=False) + "\n")

    with ThreadPoolExecutor(8) as pool:
        list(pool.map(work, jobs))
    if stop:
        raise stop[0]


def _write(ask: Ask, problem: Problem) -> Json:
    reply, usage = ask(WRITER, writer_prompt(problem), WRITER_SCHEMA)
    row: Json = {"id": problem.id, "kind": problem.kind, "expression": problem.expression}
    if reply is not None:
        row["question"] = reply["question"]
        row["options"] = [reply[letter] for letter in LETTERS]
        row["marked"] = LETTERS.index(reply["correct"])
    return row | {"usage": usage}


def _check(ask: Ask, model: str, turn: int, item: Json) -> Json:
    reply, usage = ask(model, checker_prompt(item), CHECKER_SCHEMA)
    answer = None if reply is None else reply["answer"]
    return {"model": model, "round": turn, "id": item["id"], "answer": answer, "usage": usage}


def write_questions(ask: Ask, wanted: Sequence[Problem]) -> None:
    done = {row["id"] for row in load(QUESTIONS)}
    _collect(QUESTIONS, [partial(_write, ask, p) for p in wanted if p.id not in done])


def check_questions(ask: Ask, items: Sequence[Json]) -> None:
    done = {(row["model"], row["round"], row["id"]) for row in load(VERDICTS)}
    jobs = [
        partial(_check, ask, model, turn, item)
        for model, turn in CHECKERS
        for item in items
        if (model, turn, item["id"]) not in done
    ]
    _collect(VERDICTS, jobs)


def answered() -> list[Json]:
    return [row for row in load(QUESTIONS) if "options" in row]


def spent() -> float:
    writing = sum(cost(WRITER, row["usage"]) for row in load(QUESTIONS))
    return writing + sum(cost(row["model"], row["usage"]) for row in load(VERDICTS))


def run(limit: float) -> None:
    meter = Meter(limit, spent())
    ask = claude(meter)
    write_questions(ask, problems())
    check_questions(ask, exam(answered()))
    print(f"spent ${meter.spent:.2f} of ${limit:.2f}")


# --- the report -------------------------------------------------------------------------------


def _rate(hits: int, total: int) -> str:
    interval = wilson(hits, total)
    if interval is None:
        return "none"
    return f"{hits} of {total} ({interval.low:.0%} to {interval.high:.0%})"


def _table(head: Sequence[str], rows: Sequence[Sequence[object]]) -> Iterator[str]:
    yield "| " + " | ".join(head) + " |"
    yield "|---" + "|--:" * (len(head) - 1) + "|"
    for row in rows:
        yield "| " + " | ".join(map(str, row)) + " |"
    yield ""


def _writer_rows(questions: Sequence[Json]) -> Iterator[list[object]]:
    graded = [(q["kind"], truth(q)) for q in questions]
    for kind in [*KINDS, "all"]:
        rows = [t for k, t in graded if kind in (k, "all")]
        counts = [rows.count(t) for t in ("sound", "wrong_key", "two_correct", "unreadable")]
        yield [kind, len(rows), *counts]


def _checker_rows(items: Sequence[Json], answers: dict[str, dict[str, Any]]) -> Iterator[list[str]]:
    for name, given in answers.items():
        row = [name]
        for sources in (("written wrong",), ("answer moved",), ("sound",)):
            group = [given.get(i["id"]) for i in items if i["source"] in sources]
            row.append(_rate(group.count("no"), len(group)))
        yield [*row, str(sum(given.get(i["id"]) is None for i in items))]


def _cost_rows() -> Iterator[list[object]]:
    steps = [(f"{WRITER}, writing", [cost(WRITER, row["usage"]) for row in load(QUESTIONS)])]
    for model in dict.fromkeys(model for model, _ in CHECKERS):
        costs = [cost(model, row["usage"]) for row in load(VERDICTS) if row["model"] == model]
        steps.append((f"{model}, checking", costs))
    for name, costs in steps:
        yield [name, len(costs), f"${1000 * sum(costs) / max(1, len(costs)):.2f}"]
    yield ["math_verify, checking", 0, "$0.00"]


def report() -> str:
    questions = answered()
    items = exam(questions)
    answers: dict[str, dict[str, Any]] = {"math_verify": {i["id"]: math_check(i) for i in items}}
    for model, turn in CHECKERS:
        rows = [r for r in load(VERDICTS) if (r["model"], r["round"]) == (model, turn)]
        answers[f"{model}, round {turn}"] = {r["id"]: r["answer"] for r in rows}
    first, second = (answers[f"{model}, round {turn}"] for model, turn in CHECKERS[:2])
    changed = sum(first.get(i["id"]) != second.get(i["id"]) for i in items)
    return "\n".join(
        [
            "# Results",
            "",
            "Written by `study.py report` from the replies in `data/`. Ranges are 95% intervals.",
            "",
            f"## What {WRITER} wrote",
            "",
            *_table(
                [
                    "Problem",
                    "Questions",
                    "Sound",
                    "Wrong answer marked",
                    "Two correct",
                    "Unreadable",
                ],
                list(_writer_rows(questions)),
            ),
            "## What each checker flagged",
            "",
            "The first two columns should be high and the third should be zero.",
            "",
            *_table(
                ["Checker", "Written wrong", "Answer moved", "Good questions", "No answer"],
                list(_checker_rows(items, answers)),
            ),
            f"{WRITER} saw the same {len(items)} questions twice and changed {changed} answers.",
            "",
            "## What it cost",
            "",
            *_table(["Step", "Calls", "Per 1,000 questions"], list(_cost_rows())),
            f"The whole study cost ${spent():.2f} at list prices.",
            "",
        ]
    )


def main(argv: Sequence[str]) -> int:
    match list(argv):
        case ["report"]:
            REPORT.write_text(report(), encoding="utf-8")
        case ["run", *rest]:
            try:
                run(float(rest[0]) if rest else 2.0)
            except OverBudget as error:
                print(error)
                return 1
        case _:
            print(__doc__)
            return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
