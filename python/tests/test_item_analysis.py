"""Item analysis against published figures, and how often it finds a wrong answer key."""

from __future__ import annotations

import random
from math import exp, sqrt

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ed_eval.item_analysis import cronbach_alpha, item_analysis

# Five questions from the Law School Admission Test, answered by 1,000 people: how many people
# gave each pattern of right (1) and wrong (0) answers. The expected values in the first three
# tests are the ones printed in Rizopoulos (2006, pp. 5-6) for the same data. The table also
# gives the counts for pairs and triples of questions printed on pages 8 and 9.
LSAT = {
    "00000": 3, "00001": 6, "00010": 2, "00011": 11, "00100": 1, "00101": 1, "00110": 3,
    "00111": 4, "01000": 1, "01001": 8, "01011": 16, "01101": 3, "01110": 2, "01111": 15,
    "10000": 10, "10001": 29, "10010": 14, "10011": 81, "10100": 3, "10101": 28, "10110": 15,
    "10111": 80, "11000": 16, "11001": 56, "11010": 21, "11011": 173, "11100": 11, "11101": 61,
    "11110": 28, "11111": 298,
}  # fmt: skip
LSAT_SCORES = [[int(c) for c in pattern] for pattern, count in LSAT.items() for _ in range(count)]
PRINTED_DIFFICULTY = [0.924, 0.709, 0.553, 0.763, 0.870]
PRINTED_TOTALS = [3, 20, 85, 237, 357, 298]
PRINTED_CORRELATION = [0.362, 0.566, 0.618, 0.534, 0.435]


def test_difficulty_matches_the_published_values() -> None:
    items = item_analysis(LSAT_SCORES)
    assert items is not None
    assert [round(item.difficulty, 3) for item in items] == PRINTED_DIFFICULTY
    totals = [sum(row) for row in LSAT_SCORES]
    assert [totals.count(score) for score in range(6)] == PRINTED_TOTALS


def test_uncorrected_discrimination_matches_the_published_values() -> None:
    items = item_analysis(LSAT_SCORES, corrected=False)
    assert items is not None
    # The published version divides by a standard deviation taken over n - 1 instead of n.
    n = len(LSAT_SCORES)
    ours = [item.discrimination for item in items if item.discrimination is not None]
    assert [round(value * sqrt((n - 1) / n), 3) for value in ours] == PRINTED_CORRELATION


def test_alpha_matches_a_calculation_from_the_published_values_alone() -> None:
    """The paper prints no alpha, but its difficulties and score counts are enough to get one."""
    n = sum(PRINTED_TOTALS)
    mean = sum(score * count for score, count in enumerate(PRINTED_TOTALS)) / n
    total = sum(count * (score - mean) ** 2 for score, count in enumerate(PRINTED_TOTALS)) / n
    items = sum(p * (1 - p) for p in PRINTED_DIFFICULTY)
    assert cronbach_alpha(LSAT_SCORES) == pytest.approx(5 / 4 * (1 - items / total))


def test_leaving_the_question_in_its_own_total_flatters_it() -> None:
    corrected = item_analysis(LSAT_SCORES)
    uncorrected = item_analysis(LSAT_SCORES, corrected=False)
    assert corrected is not None and uncorrected is not None
    for left_out, left_in in zip(corrected, uncorrected, strict=True):
        assert left_out.discrimination is not None and left_in.discrimination is not None
        assert left_out.discrimination < 0.2 < left_in.discrimination


def test_a_question_everyone_gets_right_has_no_discrimination() -> None:
    items = item_analysis([[1, 1, 0], [1, 0, 0], [1, 1, 1]])
    assert items is not None
    assert items[0].difficulty == 1.0
    assert items[0].discrimination is None
    assert not items[0].check_key


def test_alpha_takes_survey_answers_and_goes_negative_when_an_item_is_reversed() -> None:
    answers = [[1, 2, 1], [2, 2, 3], [4, 3, 4], [5, 5, 4]]
    # By hand: item variances 2.5, 1.5 and 1.5, total variance 14.5.
    assert cronbach_alpha(answers) == pytest.approx(1.5 * (1 - 5.5 / 14.5))
    reversed_item = [[6 - first, *rest] for first, *rest in answers]
    alpha = cronbach_alpha(reversed_item)
    assert alpha is not None and alpha < 0


@pytest.mark.parametrize(
    "scores",
    [
        [],
        [[1, 0]],
        [[], []],
        [[1], [0]],
        [[1, 0], [1]],
    ],
    ids=["no students", "one student", "no questions", "one question", "uneven rows"],
)
def test_a_table_that_is_too_small_or_uneven_is_invalid(scores: list[list[int]]) -> None:
    assert item_analysis(scores) is None
    assert cronbach_alpha(scores) is None


def test_item_analysis_takes_only_right_and_wrong() -> None:
    assert item_analysis([[1, 0], [2, 1]]) is None


def test_alpha_is_undefined_when_every_total_is_equal() -> None:
    assert cronbach_alpha([[1, 0], [0, 1]]) is None


tables = st.integers(2, 6).flatmap(
    lambda k: st.lists(st.lists(st.integers(0, 1), min_size=k, max_size=k), min_size=2, max_size=30)
)


@given(tables)
def test_scoring_a_question_backwards_flips_the_sign(scores: list[list[int]]) -> None:
    """Why a wrong key shows up at all."""
    before = item_analysis(scores)
    after = item_analysis([[1 - first, *rest] for first, *rest in scores])
    assert before is not None and after is not None
    if before[0].discrimination is None:
        assert after[0].discrimination is None
    else:
        assert after[0].discrimination == pytest.approx(-before[0].discrimination)


@given(tables, st.randoms())
def test_the_order_of_the_students_does_not_matter(
    scores: list[list[int]], rng: random.Random
) -> None:
    shuffled = rng.sample(scores, len(scores))
    assert item_analysis(shuffled) == item_analysis(scores)
    assert cronbach_alpha(shuffled) == cronbach_alpha(scores)


QUESTIONS = 10


def _quiz_with_a_wrong_key(students: int, bad: int, rng: random.Random) -> list[list[int]]:
    """Scores for a made-up class on a ten-question quiz whose key is wrong on question `bad`.

    A student who knows an answer picks it, and one who does not guesses among four options.
    On the bad question, only a wrong guess that happens to match the key is marked right.
    """
    scores: list[list[int]] = []
    for _ in range(students):
        ability = rng.gauss(0, 1)
        row: list[int] = []
        for question in range(QUESTIONS):
            hardness = -1.5 + 3 * question / (QUESTIONS - 1)
            knows = rng.random() < 1 / (1 + exp(hardness - ability))
            lucky = rng.random() < 1 / 4
            row.append(int(lucky and not knows) if question == bad else int(knows or lucky))
        scores.append(row)
    return scores


def _flag_rates(students: int, quizzes: int = 2000) -> tuple[float, float]:
    """How often the wrong key is flagged, and how often each good question is, in percent."""
    rng = random.Random(1)
    wrong = good = 0
    for _ in range(quizzes):
        bad = rng.randrange(QUESTIONS)
        items = item_analysis(_quiz_with_a_wrong_key(students, bad, rng))
        assert items is not None
        wrong += items[bad].check_key
        good += sum(item.check_key for item in items) - items[bad].check_key
    return 100 * wrong / quizzes, 100 * good / (quizzes * (QUESTIONS - 1))


# Students: wrong key flagged, good question flagged, in percent.
README_TABLE = {10: (45, 26), 30: (66, 15), 100: (82, 4), 200: (91, 0)}


@pytest.mark.parametrize(("students", "expected"), README_TABLE.items())
def test_readme_table(students: int, expected: tuple[int, int]) -> None:
    assert _flag_rates(students) == pytest.approx(expected, abs=1)
