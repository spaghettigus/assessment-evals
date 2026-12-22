"""Item analysis against published figures, and how often it finds a wrong answer key."""

from __future__ import annotations

import random
from math import exp, sqrt

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ed_eval.item_analysis import ItemStats, cronbach_alpha, item_analysis, mark

# Five questions from the Law School Admission Test, answered by 1,000 people: how many people
# gave each pattern of right (1) and wrong (0) answers. The expected values in the first three
# tests are the ones printed in Rizopoulos (2006, pp. 5-6) for the same data. The table also
# gives the counts for pairs and triples of questions printed on pages 8 to 10.
LSAT = {
    "00000": 3, "00001": 6, "00010": 2, "00011": 11, "00100": 1, "00101": 1, "00110": 3,
    "00111": 4, "01000": 1, "01001": 8, "01011": 16, "01101": 3, "01110": 2, "01111": 15,
    "10000": 10, "10001": 29, "10010": 14, "10011": 81, "10100": 3, "10101": 28, "10110": 15,
    "10111": 80, "11000": 16, "11001": 56, "11010": 21, "11011": 173, "11100": 11, "11101": 61,
    "11110": 28, "11111": 298,
}  # fmt: skip
LSAT_SCORES = [[int(c) for c in pattern] for pattern, count in LSAT.items() for _ in range(count)]
LSAT_KEY = [1] * 5
PRINTED_DIFFICULTY = [0.924, 0.709, 0.553, 0.763, 0.870]
PRINTED_TOTALS = [3, 20, 85, 237, 357, 298]
PRINTED_CORRELATION = [0.362, 0.566, 0.618, 0.534, 0.435]


def test_difficulty_matches_the_published_values() -> None:
    items = item_analysis(LSAT_SCORES, LSAT_KEY)
    assert items is not None
    assert [round(item.difficulty, 3) for item in items] == PRINTED_DIFFICULTY
    assert all(item.better_option is None for item in items)
    totals = [sum(row) for row in LSAT_SCORES]
    assert [totals.count(score) for score in range(6)] == PRINTED_TOTALS


def test_uncorrected_discrimination_matches_the_published_values() -> None:
    items = item_analysis(LSAT_SCORES, LSAT_KEY, corrected=False)
    assert items is not None
    # The published version is (mean total if right - mean total if wrong) * sqrt(p * (1 - p)) / sd.
    # Its sd is taken over n - 1 and its p * (1 - p) over n, so it is smaller by this factor.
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
    corrected = item_analysis(LSAT_SCORES, LSAT_KEY)
    uncorrected = item_analysis(LSAT_SCORES, LSAT_KEY, corrected=False)
    assert corrected is not None and uncorrected is not None
    for left_out, left_in in zip(corrected, uncorrected, strict=True):
        assert left_out.discrimination is not None and left_in.discrimination is not None
        assert left_out.discrimination < 0.2 < left_in.discrimination


def test_a_question_everyone_gets_right_has_no_discrimination() -> None:
    items = item_analysis([[1, 1, 0], [1, 0, 0], [1, 1, 1]], [1, 1, 1])
    assert items is not None
    assert items[0] == ItemStats(difficulty=1.0, discrimination=None, better_option=None)


# Three questions, all keyed to option 0. Each row is one student.
RIGHT, WRONG = [0, 0], [1, 1]


def _first_question(*first: tuple[int | None, list[int]]) -> ItemStats:
    """The result for a question answered like this by students who got the rest right or wrong."""
    items = item_analysis([[choice, *rest] for choice, rest in first], [0, 0, 0])
    assert items is not None
    return items[0]


def test_the_strong_students_agreeing_on_another_option_points_to_it() -> None:
    result = _first_question((2, RIGHT), (2, RIGHT), (2, RIGHT), (0, WRONG), (1, WRONG))
    assert result.better_option == 2


def test_a_popular_option_that_only_the_weak_students_chose_is_a_good_wrong_answer() -> None:
    result = _first_question((0, RIGHT), (0, RIGHT), (3, WRONG), (3, WRONG), (3, WRONG))
    assert result.better_option is None


def test_an_option_no_more_popular_than_the_key_is_not_enough() -> None:
    result = _first_question((2, RIGHT), (2, RIGHT), (0, WRONG), (0, WRONG))
    assert result.discrimination == -1
    assert result.better_option is None


def test_a_whole_class_agreeing_on_another_option_points_to_it() -> None:
    result = _first_question((1, RIGHT), (1, RIGHT), (1, WRONG))
    assert result.difficulty == 0
    assert result.better_option == 1


def test_a_skip_is_marked_wrong_and_is_never_the_better_option() -> None:
    result = _first_question((None, RIGHT), (None, RIGHT), (None, RIGHT), (0, WRONG))
    assert result.difficulty == 0.25
    assert result.better_option is None


@pytest.mark.parametrize("last", [2, None], ids=["another option", "a skip"])
def test_one_strong_student_does_not_outvote_a_class_that_left_the_key_alone(
    last: int | None,
) -> None:
    result = _first_question(*[(1, RIGHT)] * 9, *[(1, WRONG)] * 20, (last, RIGHT))
    assert result.difficulty == 0
    assert result.better_option == 1


def test_popularity_decides_when_every_student_did_equally_well_on_the_rest() -> None:
    result = _first_question((1, RIGHT), (1, RIGHT), (0, RIGHT))
    assert result.discrimination is None
    assert result.better_option == 1


def test_an_option_that_fits_only_as_well_as_the_key_is_enough() -> None:
    result = _first_question((1, RIGHT), (1, WRONG), (1, RIGHT), (1, WRONG), (0, RIGHT), (0, WRONG))
    assert result.discrimination == 0
    assert result.better_option == 1


def test_the_most_popular_of_several_better_options_is_reported() -> None:
    result = _first_question((1, RIGHT), (1, RIGHT), (1, WRONG), (3, RIGHT), (3, RIGHT), (0, WRONG))
    assert result.better_option == 1


def test_a_tie_in_popularity_goes_to_the_option_that_fits_the_strong_students_best() -> None:
    result = _first_question((1, RIGHT), (1, WRONG), (3, RIGHT), (3, RIGHT), (0, WRONG))
    assert result.better_option == 3


def test_a_full_tie_goes_to_the_option_listed_first() -> None:
    result = _first_question((2, RIGHT), (2, WRONG), (1, RIGHT), (1, WRONG), (0, WRONG))
    assert result.better_option == 1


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
        [[1, 0], [0, 1], [1]],
    ],
    ids=["no students", "one student", "no questions", "one question", "uneven", "uneven later"],
)
def test_a_table_that_is_too_small_or_uneven_is_invalid(scores: list[list[int]]) -> None:
    assert item_analysis(scores, [1] * len(scores[0] if scores else [])) is None
    assert cronbach_alpha(scores) is None


def test_a_key_of_the_wrong_length_is_invalid() -> None:
    assert item_analysis([[1, 0], [0, 1]], [1]) is None
    assert item_analysis([[1, 0], [0, 1]], [1, 0, 1]) is None
    with pytest.raises(ValueError):
        mark([[1, 0], [0, 1]], [1])


def test_alpha_is_undefined_when_every_total_is_equal() -> None:
    assert cronbach_alpha([[1, 0], [0, 1]]) is None


tables = st.integers(2, 6).flatmap(
    lambda k: st.lists(st.lists(st.integers(0, 3), min_size=k, max_size=k), min_size=2, max_size=30)
)


@given(tables)
def test_marking_a_two_option_question_backwards_flips_the_sign(answers: list[list[int]]) -> None:
    """Why a wrong key shows up at all."""
    two_options = [[first % 2, *rest] for first, *rest in answers]
    others = [0] * (len(answers[0]) - 1)
    right = item_analysis(two_options, [0, *others])
    wrong = item_analysis(two_options, [1, *others])
    assert right is not None and wrong is not None
    if right[0].discrimination is None:
        assert wrong[0].discrimination is None
    else:
        assert wrong[0].discrimination == pytest.approx(-right[0].discrimination)


@given(tables, st.randoms())
def test_the_order_of_the_students_does_not_matter(
    answers: list[list[int]], rng: random.Random
) -> None:
    key = [0] * len(answers[0])
    shuffled = rng.sample(answers, len(answers))
    assert item_analysis(shuffled, key) == item_analysis(answers, key)
    assert cronbach_alpha(shuffled) == cronbach_alpha(answers)


@given(tables)
def test_leaving_the_question_in_its_total_does_not_change_the_better_option(
    answers: list[list[int]],
) -> None:
    key = [0] * len(answers[0])
    left_out = item_analysis(answers, key)
    left_in = item_analysis(answers, key, corrected=False)
    assert left_out is not None and left_in is not None
    assert [i.better_option for i in left_out] == [i.better_option for i in left_in]


QUESTIONS = 10
OPTIONS = 4
# Option 0 is always the right answer. A wrong key marks option 1 instead.
TRUTH, MARKED_BY_MISTAKE = 0, 1


def _class_answers(
    students: int, tempting: bool, hard: bool, rng: random.Random, spread: float = 1.0
) -> list[list[int]]:
    """A made-up class. A student who knows an answer picks it, and one who does not guesses.

    With `tempting`, half of the guesses go to option 1, the one a wrong key would mark. With
    `hard`, the easiest question is one that an average student knows half of the time. `spread` is
    how far apart the students are in ability.
    """
    easiest = 0.0 if hard else -1.5
    weights = [1, 3, 1, 1] if tempting else [1, 1, 1, 1]
    answers: list[list[int]] = []
    for _ in range(students):
        ability = rng.gauss(0, spread)
        row: list[int] = []
        for question in range(QUESTIONS):
            hardness = easiest + 3 * question / (QUESTIONS - 1)
            knows = rng.random() < 1 / (1 + exp(hardness - ability))
            row.append(TRUTH if knows else rng.choices(range(OPTIONS), weights)[0])
        answers.append(row)
    return answers


def _flags(item: ItemStats) -> tuple[bool, bool, bool]:
    """Whether `item_analysis` flags the question, whether the simpler rule does, and either."""
    ours = item.better_option is not None
    simpler = item.discrimination is not None and item.discrimination < 0
    return ours, simpler, ours or simpler


def _flag_rates(items: list[ItemStats]) -> list[float]:
    return [100 * sum(_flags(item)[rule] for item in items) / len(items) for rule in range(3)]


def _caught_and_flagged(
    students: int, tempting: bool, hard: bool
) -> tuple[list[float], list[float]]:
    """For each rule, how often the wrong key is flagged, and each good question, in percent."""
    rng = random.Random(1)
    quizzes = 2000
    wrong: list[ItemStats] = []
    good: list[ItemStats] = []
    for _ in range(quizzes):
        bad = rng.randrange(QUESTIONS)
        key = [MARKED_BY_MISTAKE if q == bad else TRUTH for q in range(QUESTIONS)]
        items = item_analysis(_class_answers(students, tempting, hard, rng), key)
        assert items is not None
        wrong.append(items.pop(bad))
        good.extend(items)
    return _flag_rates(wrong), _flag_rates(good)


# (students, tempting, hard): for each rule and for both together, the wrong keys caught and the
# good questions flagged, in percent. The README's figures come from 15,000 quizzes or more, and
# 2,000 can land up to three points away.
README_TABLE = {
    (30, False, False): ((85, 66, 87), (0, 16, 16)),
    (30, True, False): ((75, 79, 87), (3, 13, 13)),
    (30, True, True): ((37, 69, 74), (17, 23, 28)),
    (100, False, False): ((96, 83, 96), (0, 3, 3)),
    (100, True, False): ((87, 94, 97), (1, 2, 2)),
    (100, True, True): ((43, 82, 85), (10, 10, 14)),
}


@pytest.mark.parametrize(("setup", "expected"), README_TABLE.items())
def test_readme_table(
    setup: tuple[int, bool, bool], expected: tuple[tuple[int, ...], tuple[int, ...]]
) -> None:
    caught, flagged = _caught_and_flagged(*setup)
    assert caught == pytest.approx(expected[0], abs=3)
    assert flagged == pytest.approx(expected[1], abs=1)


@pytest.mark.parametrize(
    ("tempting", "hard", "ours", "simpler"),
    [(False, False, (0.6, 0.75), (0.04, 0.06)), (True, True, (0.02, 0.035), (0.02, 0.035))],
    ids=["typical", "hard and tempting"],
)
def test_readme_share_of_flags_that_are_real(
    tempting: bool, hard: bool, ours: tuple[float, float], simpler: tuple[float, float]
) -> None:
    """With 30 students, when one key in a hundred is wrong and most quizzes have none."""
    caught, _ = _caught_and_flagged(30, tempting, hard)
    rng = random.Random(2)
    clean: list[ItemStats] = []
    for _ in range(4000):
        items = item_analysis(_class_answers(30, tempting, hard, rng), [TRUTH] * QUESTIONS)
        assert items is not None
        clean.extend(items)
    flagged = _flag_rates(clean)
    for rule, (low, high) in enumerate((ours, simpler)):
        real = caught[rule] / (caught[rule] + 99 * flagged[rule])
        assert low < real < high


def test_readme_figure_for_a_class_of_equally_strong_students() -> None:
    """With 100 students and either rule, the share of good questions flagged on a sound quiz."""
    rng = random.Random(1)
    items: list[ItemStats] = []
    for _ in range(1000):
        found = item_analysis(_class_answers(100, False, False, rng, 0.4), [TRUTH] * QUESTIONS)
        assert found is not None
        items.extend(found)
    assert 28 < _flag_rates(items)[2] < 38
