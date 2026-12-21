"""An end-to-end run of the harness on a scripted quiz-writing pipeline.

Two arms, a baseline and a candidate, write short multiple-choice items on fractions and quote
a passage. Every "model" here is a plain function over a seeded `random.Random`, so nothing calls
a network and the output is the same on every run:

    uv run python examples/quiz_pipeline.py

The report goes to standard output. `examples/report.md` is that output, and a test keeps the
two equal.
"""

from __future__ import annotations

import random
import uuid
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from fractions import Fraction

from ed_eval import grounding
from ed_eval.harness import (
    Arm,
    Call,
    Context,
    Fixture,
    Grade,
    Item,
    JsonObject,
    Judge,
    Model,
    Recorder,
    Run,
    Scenario,
    SoftOutcome,
    Throttled,
    Truncated,
    agreement,
    ask,
    build_pairs,
    collapsed,
    disagreements,
    finalise,
    join,
    lint,
    percent,
    reconcile,
    render,
    table,
)
from ed_eval.harness import run as run_scenarios
from ed_eval.math_verify import ClaimStatus, Relation, verify_claim

PASSAGE = (
    "Water moves between the ocean, the air and the land in a cycle that never stops. "
    "Heat from the sun turns liquid water at the surface of the ocean into vapour, which rises "
    "because warm air is lighter than cool air. High in the sky the vapour cools and condenses "
    "into tiny droplets, and the droplets gather into clouds. When the droplets grow heavy enough "
    "they fall as rain or snow. Some of this water soaks into the soil and feeds plants, some "
    "collects in rivers, and some returns to the ocean, where the cycle begins again. Because the "
    "total amount of water on Earth changes very little, the same water has been used over and "
    "over for millions of years."
)

# Each topic names a sentence of the passage and one word the scripted model can get wrong in it.
TOPICS = (
    ("why vapour rises", "warm air is lighter than cool air", "lighter", "heavier"),
    ("how clouds form", "the vapour cools and condenses into tiny droplets", "cools", "warms"),
    (
        "when rain falls",
        "When the droplets grow heavy enough they fall as rain or snow",
        "heavy",
        "light",
    ),
    (
        "how long water lasts",
        "the same water has been used over and over for millions of years",
        "over and over",
        "once",
    ),
)

OPERATORS = {"fraction_sum": "+", "fraction_difference": "-", "fraction_product": "*"}
FRACTIONS = ("1/2", "1/3", "2/3", "1/4", "3/4", "1/5", "2/5", "3/5", "1/6", "5/6", "1/8", "3/8")
REPEATS = 16


@dataclass(frozen=True)
class Profile:
    """How often a scripted model makes each mistake, and the provider faults scripted for its run.

    `faults` maps (scenario, repeat, attempt) to the error raised there.
    """

    name: str
    seed: int
    wrong_key: float
    misquote: float
    wordy: float
    duplicate: float
    faults: Mapping[tuple[str, int, int], Exception] = field(default_factory=dict)


BASELINE = Profile("baseline", seed=1, wrong_key=0.30, misquote=0.30, wordy=0.50, duplicate=0.20)
CANDIDATE = Profile(
    "candidate",
    seed=2,
    wrong_key=0.04,
    misquote=0.04,
    wordy=0.12,
    duplicate=0.05,
    faults={
        # An environment failure that passes on the retry.
        ("fraction_sum", 7, 1): TimeoutError("provider timed out"),
        # Two attempts refused in a row: the repeat ends inconclusive.
        ("quote_support", 5, 1): Throttled("provider refused service"),
        ("quote_support", 5, 2): Throttled("provider refused service"),
        ("fraction_product", 9, 1): Truncated("response stopped at the output limit"),
    },
)


# --- The scripted model ---------------------------------------------------------------------


def scripted_model(profile: Profile) -> Model:
    """A model whose mistakes come from the request's seed, so a repeat is the same every run."""

    def model(request: JsonObject) -> JsonObject:
        rng = random.Random(_int(request, "seed"))
        if request["task"] == "write_item":
            return _write_item(profile, rng, request)
        return _quote(profile, rng, request)

    return model


def _write_item(profile: Profile, rng: random.Random, request: JsonObject) -> JsonObject:
    first, second = (Fraction(f) for f in _strings(request, "operands"))
    operator = _text(request, "operator")
    answer = {"+": first + second, "-": first - second, "*": first * second}[operator]
    # The draws are made in a fixed order, so a lower rate makes a subset of the mistakes.
    wrong_key = rng.random() < profile.wrong_key
    wordy = rng.random() < profile.wordy
    duplicate = rng.random() < profile.duplicate

    neighbours = [
        Fraction(answer.numerator + 1, answer.denominator),
        Fraction(answer.numerator, answer.denominator + 1),
        Fraction(answer.numerator + 2, answer.denominator),
        answer * 2,
        answer / 2,
    ]
    wrong = list(dict.fromkeys(f for f in neighbours if f != answer))[:3]
    options = [str(f) for f in (answer, *wrong)]
    rng.shuffle(options)
    correct = options.index(str(answer))
    others = [i for i in range(4) if i != correct]
    if duplicate:
        options[others[1]] = options[others[0]]
    key = others[2] if wrong_key else correct

    given = f"({first}) * ({second})" if operator == "*" else f"{first} {operator} {second}"
    stem = (
        f"Without using a calculator, work out the value of {given} and then choose the "
        "option that matches your answer."
        if wordy
        else f"What is {given}?"
    )
    claim: JsonObject = {"relation": "value", "given": given}
    return {"stem": stem, "options": list(options), "key": [key], "claim": claim}


def _quote(profile: Profile, rng: random.Random, request: JsonObject) -> JsonObject:
    _, sentence, right, wrong = next(t for t in TOPICS if t[0] == _text(request, "topic"))
    return {
        "quote": sentence.replace(right, wrong) if rng.random() < profile.misquote else sentence
    }


def wording_judge(seed: int, failure_rate: float = 0.1) -> Judge:
    """Approves a stem that is a short question. Its call sometimes raises, as a provider's does."""
    rng = random.Random(seed)

    def judge(request: JsonObject) -> JsonObject:
        if rng.random() < failure_rate:
            raise TimeoutError("judge timed out")
        stem = _text(request, "stem")
        return {"approve": stem.endswith("?") and len(stem.split()) <= 12}

    return judge


# --- The pipeline and its scenarios ---------------------------------------------------------


def _text(payload: JsonObject, key: str) -> str:
    value = payload[key]
    assert isinstance(value, str), f"{key} should be text"
    return value


def _int(payload: JsonObject, key: str) -> int:
    value = payload[key]
    assert isinstance(value, int), f"{key} should be a number"
    return value


def _strings(payload: JsonObject, key: str) -> list[str]:
    value = payload[key]
    assert isinstance(value, list) and all(isinstance(v, str) for v in value), (
        f"{key} should be text"
    )
    return [str(v) for v in value]


def _request(
    profile: Profile, scenario: str, repeat: int, task: str, extra: JsonObject
) -> JsonObject:
    seed_text = f"{profile.name}/{scenario}/{repeat}"
    rng = random.Random(seed_text)
    instructions = {
        "write_item": (
            "Write one multiple-choice question that asks for the value of an expression. "
            "Give four options, say which one is correct, and state the expression."
        ),
        "quote": "Quote one sentence from the passage that supports the topic, word for word.",
    }
    return {
        "task": task,
        "instruction": instructions[task],
        # The id and the seed change from run to run, and replay forgives both.
        "request_id": str(uuid.UUID(int=rng.getrandbits(128), version=4)),
        "seed": rng.getrandbits(32),
        **extra,
    }


def item_scenario(name: str, profile: Profile, call: Call, judge: Judge) -> Scenario:
    def body(context: Context) -> None:
        _fault(profile, name, context)
        rng = random.Random(f"{profile.name}/{name}/{context.repeat}/operands")
        first, second = rng.sample(FRACTIONS, 2)
        if OPERATORS[name] == "-" and Fraction(first) < Fraction(second):
            first, second = second, first
        request = _request(
            profile,
            name,
            context.repeat,
            "write_item",
            {"operator": OPERATORS[name], "operands": [first, second]},
        )
        response = call(f"{name}.write_item", request)

        stem, options, key = response["stem"], response["options"], response["key"]
        claim = response["claim"]
        assert isinstance(stem, str) and isinstance(options, list) and isinstance(key, list)
        assert isinstance(claim, dict) and isinstance(claim["given"], str)
        item = Item(name, stem, tuple(str(o) for o in options), tuple(int(str(k)) for k in key))

        flaws = lint(item)
        context.note(
            "no_item_flaw",
            SoftOutcome.MISSED if flaws else SoftOutcome.MET,
            ", ".join(f.kind.value for f in flaws),
        )
        try:
            approved = ask_wording(judge, stem)
        except Exception as error:
            context.note("judge_approves_wording", SoftOutcome.SKIPPED, type(error).__name__)
        else:
            context.note(
                "judge_approves_wording", SoftOutcome.MET if approved else SoftOutcome.MISSED
            )

        # Hard check last, so that a failed repeat still contributes its soft observations.
        result = verify_claim(Relation.VALUE, claim["given"], item.options, item.key[0], item.stem)
        if result.status is not ClaimStatus.VERIFIED:
            raise AssertionError(f"the answer key was {result.status.value}: {result.reason}")

    return Scenario(name, body)


def ask_wording(judge: Judge, stem: str) -> bool:
    return judge({"stem": stem}).get("approve") is True


def quote_scenario(profile: Profile, call: Call) -> Scenario:
    def body(context: Context) -> None:
        _fault(profile, "quote_support", context)
        topic = TOPICS[context.repeat % len(TOPICS)][0]
        request = _request(
            profile, "quote_support", context.repeat, "quote", {"topic": topic, "passage": PASSAGE}
        )
        quote = call("quote_support.quote", request)["quote"]
        assert isinstance(quote, str)
        if grounding.verify(PASSAGE, quote) is None:
            raise AssertionError(f"the quotation is not in the passage: {quote!r}")

    return Scenario("quote_support", body)


def _fault(profile: Profile, scenario: str, context: Context) -> None:
    """Raise the provider fault scripted for this attempt, if there is one."""
    error = profile.faults.get((scenario, context.repeat, context.attempt))
    if error is not None:
        raise error


def fake_clock(seed: int) -> Callable[[], float]:
    """A clock that moves by a scripted amount at every reading, so times never vary."""
    rng = random.Random(seed)
    now_ms = 0

    def clock() -> float:
        nonlocal now_ms
        step = rng.randint(80, 900)
        now_ms += step * 8 if rng.random() < 0.04 else step
        return now_ms / 1000

    return clock


def run_arm(profile: Profile, call: Call | None = None) -> Run:
    if call is None:
        model = scripted_model(profile)

        def call(label: str, request: JsonObject) -> JsonObject:
            return model(request)

    judge = wording_judge(profile.seed)
    scenarios = [item_scenario(name, profile, call, judge) for name in OPERATORS]
    scenarios.append(quote_scenario(profile, call))
    return run_scenarios(scenarios, REPEATS, clock=fake_clock(profile.seed + 100))


def record_candidate() -> tuple[Run, Fixture]:
    """Run the candidate while recording each model call, so a test can replay them."""
    recorder = Recorder(scripted_model(CANDIDATE))
    return run_arm(CANDIDATE, recorder), recorder.fixture


# --- Blind pairwise comparison --------------------------------------------------------------


def pairwise_section() -> str:
    operands = {f"sum-{i + 1:02d}": (FRACTIONS[i % 12], FRACTIONS[(i + 3) % 12]) for i in range(20)}
    tasks = {
        task: f"Write a question that asks for {x} + {y}." for task, (x, y) in operands.items()
    }
    outputs: dict[str, dict[str, str]] = {}
    for profile in (BASELINE, CANDIDATE):
        model = scripted_model(profile)
        outputs[profile.name] = {}
        for i, (task, pair) in enumerate(operands.items()):
            # Both arms get the same seed for a task, so they differ only where their rates do.
            extra: JsonObject = {"operator": "+", "operands": list(pair)}
            stem = model(_request(BASELINE, "pairwise", i, "write_item", extra))["stem"]
            assert isinstance(stem, str)
            outputs[profile.name][task] = stem

    pairing = build_pairs(
        tasks,
        Arm(BASELINE.name, outputs["baseline"]),
        Arm(CANDIDATE.name, outputs["candidate"]),
        seed=3,
    )
    summary = reconcile(ask(pairing, _position_biased_judge()))
    rows = [
        [f"{summary.x.capitalize()} wins", str(summary.wins_x)],
        [f"{summary.y.capitalize()} wins", str(summary.wins_y)],
        ["Ties, including the disagreements", str(summary.ties)],
        ["Judge errors, left out of every rate", str(summary.errors)],
    ]
    interval = summary.y_win_interval
    assert interval is not None
    return "\n".join(
        [
            "## Pairwise comparison",
            "",
            f"{len(pairing.pairs)} tasks, each judged twice with the two outputs swapped. The "
            "judge prefers a shorter stem when the lengths differ clearly, and otherwise picks "
            "slot A.",
            "",
            table(["Result", "Tasks"], rows, "lr"),
            "",
            f"The rows add up to the {len(pairing.pairs)} tasks asked. Of the {summary.ties} ties, "
            f"{summary.disagreed} were disagreements: the two orders named different arms, or one "
            "said tie.",
            "",
            f"- {summary.y.capitalize()} win rate over {summary.complete} complete tasks: "
            f"{percent(summary.y_win_rate)} ({percent(interval.low)} to {percent(interval.high)}).",
            f"- The two orders agreed on {percent(summary.swap_agreement)} of complete tasks.",
            f"- Slot A was named in {percent(summary.slot_a_share)} of the verdicts on complete "
            "tasks that named a winner. The swap rule turns that bias into ties instead of wins.",
        ]
    )


def _position_biased_judge() -> Judge:
    calls = 0

    def judge(request: JsonObject) -> JsonObject:
        nonlocal calls
        calls += 1
        if calls == 5:
            raise TimeoutError("judge timed out")
        a, b = len(_text(request, "A").split()), len(_text(request, "B").split())
        # Equally good outputs go to slot A: the position bias the swap is there to remove.
        return {"winner": "B" if a - b >= 4 else "A"}

    return judge


# --- Grader agreement -----------------------------------------------------------------------

CATEGORIES = ("sound", "minor_flaw", "defective")


def agreement_section() -> str:
    rng = random.Random(8)
    truth = [rng.choice(CATEGORIES) for _ in range(12)]
    items = [f"item-{i + 1:02d}" for i in range(12)]

    def grader(error_rate: float) -> list[Grade]:
        return [
            Grade(item, rng.choice(CATEGORIES) if rng.random() < error_rate else grade)
            for item, grade in zip(items, truth, strict=True)
        ]

    joined = join(grader(0.2), grader(0.25))
    result = agreement(joined, CATEGORIES)
    two_way = collapsed(joined, {"defective": ["defective"], "usable": ["sound", "minor_flaw"]})
    settled = finalise(joined, {d.item: truth[items.index(d.item)] for d in disagreements(joined)})

    matrix = table(
        ["Grader 1 \\ Grader 2", *CATEGORIES],
        [[name, *map(str, row)] for name, row in zip(CATEGORIES, result.matrix, strict=True)],
        "lrrr",
    )
    final = {f.item: f for f in settled.grades}
    adjudicated = disagreements(joined)
    finals = table(
        ["Item", "Grader 1", "Grader 2", "Final grade"],
        [[d.item, d.first, d.second, final[d.item].grade] for d in adjudicated],
        "llll",
    )
    agreed = len(settled.grades) - len(adjudicated)
    return "\n".join(
        [
            "## Grader agreement",
            "",
            "Twelve items are graded by two graders who do not see each other's grades. The items "
            "are scripted: a seeded generator draws a true grade for each, and each grader repeats "
            "it except for a chance of error (20% and 25%). A third scripted grader adjudicates "
            "with the true grade. Rows are the first grader and columns the second.",
            "",
            matrix,
            "",
            f"- Raw agreement {percent(result.raw)}, Cohen's kappa {_kappa(result.kappa)}.",
            f"- Defective or usable: raw agreement {percent(two_way.raw)}, "
            f"kappa {_kappa(two_way.kappa)}.",
            f"- {len(disagreements(joined))} items were graded differently and went to a third "
            "grader.",
            "",
            "## Final grades",
            "",
            f"The {len(adjudicated)} items below were adjudicated. The other {agreed} were agreed "
            "and keep the grade both graders gave.",
            "",
            finals,
        ]
    )


def _kappa(value: float | None) -> str:
    return "undefined" if value is None else f"{value:.2f}"


# --- The report -----------------------------------------------------------------------------


def failures_section() -> str:
    """What each scripted failure stands for, so that the counts below can be read."""
    rows = [
        ["Wrong option marked correct", "The model miscalculates", "Repeat fails"],
        ["Wrong option listed twice", "Careless question writing", "Counted as a rate"],
        ["Long-winded question", "Careless question writing", "Counted as a rate"],
        ["A quotation with one word changed", "The model misquotes its source", "Repeat fails"],
        ["Reply stopped at the output limit", "The answer arrives cut short", "Repeat fails"],
        ["Timeout", "The provider hangs once", "Tried again"],
        ["Two refusals in a row", "The provider throttles", "Repeat is inconclusive"],
        ["Judge that favours slot A", "A judge model's position bias", "Pair becomes a tie"],
    ]
    return "## What is scripted\n\n" + table(
        ["Scripted failure", "What it stands for", "What the harness does"], rows, "lll"
    )


def build_report() -> str:
    baseline = run_arm(BASELINE)
    candidate, fixture = record_candidate()
    title, _, body = render(candidate, baseline).rstrip("\n").partition("\n\n")
    calls = len(fixture.turns)
    sections = [
        title,
        "Every model, judge and grader in this report is a scripted function, and the run is "
        "offline.",
        failures_section(),
        body,
        "## Model calls\n\n"
        f"The candidate run made {len(candidate.attempts)} attempts and {calls} model calls. An "
        "attempt makes one model call unless a scripted provider fault stops it first, which "
        f"happened {len(candidate.attempts) - calls} times. The judge's calls are not model calls "
        "and are not counted.",
        pairwise_section(),
        agreement_section(),
    ]
    return "\n\n".join(sections) + "\n"


def main() -> None:
    print(build_report(), end="")


if __name__ == "__main__":
    main()
