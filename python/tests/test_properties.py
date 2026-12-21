"""Property tests for behaviour the vectors only sample."""

from __future__ import annotations

import random

from hypothesis import assume, given
from hypothesis import strategies as st

from ed_eval import stats
from ed_eval.math_verify import CheckStatus, Relation, check

_ATOMS = st.sampled_from(["x", "y", "2", "3", "1/2", "0.5", "(x+1)", "(y-2)", "x^2", "2x"])
_EXPRESSIONS = st.lists(_ATOMS, min_size=1, max_size=5).map(" + ".join)


@given(_EXPRESSIONS)
def test_expression_is_equivalent_to_itself(expression: str) -> None:
    assert check(Relation.EQUIVALENT, expression, expression).status is CheckStatus.MATCH


@given(st.lists(_ATOMS, min_size=1, max_size=5), st.randoms(use_true_random=False))
def test_reordering_terms_keeps_equivalence(terms: list[str], rng: random.Random) -> None:
    shuffled = list(terms)
    rng.shuffle(shuffled)
    result = check(Relation.EQUIVALENT, " + ".join(terms), " + ".join(shuffled))
    assert result.status is CheckStatus.MATCH


@given(st.text(max_size=40), st.sampled_from(list(Relation)))
def test_arbitrary_strings_never_raise(text: str, relation: Relation) -> None:
    result = check(relation, text, text)
    assert result.status in set(CheckStatus)


@given(st.text(alphabet="xy+-*/^()=0123456789. \u00b1or,and", max_size=40))
def test_expression_shaped_strings_never_raise(text: str) -> None:
    for relation in Relation:
        check(relation, "x + y = 3", text)
        check(relation, text, "x")


@given(st.integers(min_value=1, max_value=10_000), st.data())
def test_wilson_interval_is_in_unit_range_and_contains_the_rate(
    trials: int, data: st.DataObject
) -> None:
    successes = data.draw(st.integers(min_value=0, max_value=trials))
    interval = stats.wilson(successes, trials)
    assert interval is not None
    rate = successes / trials
    assert 0.0 <= interval.low <= interval.high <= 1.0
    assert interval.low - 1e-12 <= rate <= interval.high + 1e-12


@given(st.lists(st.integers(min_value=0, max_value=1000), min_size=2, max_size=6))
def test_kappa_of_a_diagonal_matrix_is_one(diagonal: list[int]) -> None:
    assume(sum(1 for count in diagonal if count > 0) >= 2)
    size = len(diagonal)
    matrix = [[diagonal[i] if i == j else 0 for j in range(size)] for i in range(size)]
    kappa = stats.cohen_kappa(matrix)
    assert kappa is not None
    assert abs(kappa - 1.0) < 1e-9
