"""The answer-key study, offline: its published table must follow from its saved replies."""

from __future__ import annotations

import random
import sys
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

from ed_eval.math_verify import CheckStatus, check

STUDY = Path(__file__).parent.parent / "studies" / "answer_keys"
sys.path.insert(0, str(STUDY))

import study  # noqa: E402

QUESTION: dict[str, Any] = {
    "id": "q",
    "kind": "fractions",
    "expression": "3/4 + 1/8",
    "question": "What is 3/4 + 1/8?",
    "options": ["7/8", "4/12", "1/2", "5/8"],
    "marked": 0,
}


def test_the_checked_in_report_is_what_the_saved_replies_say() -> None:
    assert study.REPORT.read_text(encoding="utf-8") == study.report()


def test_every_saved_question_answers_the_problem_it_was_asked_about() -> None:
    asked = {p.id: p.expression for p in study.problems()}
    saved = study.load(study.QUESTIONS)
    assert {row["id"]: row["expression"] for row in saved} == asked


def test_every_checker_saw_the_whole_exam_once() -> None:
    items = sorted(item["id"] for item in study.exam(study.answered()))
    for model, turn in study.CHECKERS:
        rows = [r for r in study.load(study.VERDICTS) if (r["model"], r["round"]) == (model, turn)]
        assert sorted(row["id"] for row in rows) == items


def test_the_two_ways_of_working_out_an_answer_agree() -> None:
    rng = random.Random(1)
    problems = study.problems()
    for problem in problems:
        same_kind = [p for p in problems if p.kind == problem.kind]
        for other in [problem, *rng.sample(same_kind, 2)]:
            equal = study.values(problem.expression) == study.values(other.expression)
            verdict = check(problem.relation, problem.expression, other.expression).status
            assert (verdict is CheckStatus.MATCH) == equal


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        ({}, "sound"),
        ({"marked": 1}, "wrong_key"),
        ({"options": ["7/8", "0.875", "1/2", "5/8"]}, "two_correct"),
        ({"options": ["7/8", "about 1", "1/2", "5/8"]}, "unreadable"),
    ],
)
def test_truth(change: dict[str, Any], expected: str) -> None:
    assert study.truth(QUESTION | change) == expected


@pytest.mark.parametrize("text", ["x = 3", "1 1/2", "7/8 cups", "", "1/0", "2^9"])
def test_values_refuses_what_it_cannot_read(text: str) -> None:
    assert study.values(text) is None


def test_values_are_exact() -> None:
    assert study.values("0.1x") == [Fraction(1, 10) * x for x in study._POINTS]
    assert study.values("2(x+1)(x-3)") == study.values("2x^2 - 4x - 6")
    assert study.values("-x^2") == [-(x * x) for x in study._POINTS]


def test_a_moved_answer_is_wrong_and_every_other_label_is_kept() -> None:
    expected = {"sound": {"sound"}, "answer moved": {"wrong_key"}}
    expected["written wrong"] = {"wrong_key", "two_correct"}
    for item in study.exam(study.answered()):
        assert study.truth(item) in expected[item["source"]]


def test_the_meter_stops_before_the_limit_and_counts_what_was_spent() -> None:
    meter = study.Meter(limit=0.01, spent=0.0)
    for _ in range(2):
        meter.settle(meter.reserve(study.WRITER), 0.004)
    with pytest.raises(study.OverBudget):
        meter.reserve(study.WRITER)
    assert meter.spent == pytest.approx(0.008)


def test_a_reply_that_is_already_saved_is_not_asked_for_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(study, "QUESTIONS", tmp_path / "questions.jsonl")
    asked: list[str] = []

    def ask(model: str, prompt: str, schema: study.Json) -> tuple[study.Json, study.Json]:
        asked.append(prompt)
        reply = {"question": "Q", "A": "1", "B": "2", "C": "3", "D": "4", "correct": "B"}
        return reply, {"input": 1, "output": 1}

    study.write_questions(ask, study.problems()[:3])
    study.write_questions(ask, study.problems()[:5])
    assert len(asked) == 5
    assert [row["marked"] for row in study.answered()] == [1] * 5
