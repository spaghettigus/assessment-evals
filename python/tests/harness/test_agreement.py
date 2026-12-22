"""Joining, agreement, collapsing, and adjudication of two grade sets."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ed_eval import stats
from ed_eval.harness import (
    Final,
    Grade,
    GradeSetError,
    Joined,
    Source,
    agreement,
    collapsed,
    disagreements,
    finalize,
    join,
)

CATEGORIES = ("good", "weak", "bad")


def grades(*pairs: tuple[str, str]) -> list[Grade]:
    return [Grade(item, grade) for item, grade in pairs]


class TestJoin:
    def test_pairs_by_item_in_the_order_of_the_first_set(self) -> None:
        first = grades(("b", "good"), ("a", "bad"))
        second = grades(("a", "weak"), ("b", "good"))
        assert join(first, second) == (Joined("b", "good", "good"), Joined("a", "bad", "weak"))

    @pytest.mark.parametrize("empty", ["first", "second", "both"])
    def test_an_empty_set_raises(self, empty: str) -> None:
        full = grades(("a", "good"))
        first = [] if empty in ("first", "both") else full
        second = [] if empty in ("second", "both") else full
        with pytest.raises(GradeSetError, match="empty"):
            join(first, second)

    def test_an_item_twice_in_one_set_raises(self) -> None:
        twice = grades(("a", "good"), ("a", "good"))
        once = grades(("a", "good"))
        with pytest.raises(GradeSetError, match="twice in the first"):
            join(twice, once)
        with pytest.raises(GradeSetError, match="twice in the second"):
            join(once, twice)

    def test_an_item_in_one_set_only_raises_and_is_named(self) -> None:
        with pytest.raises(GradeSetError, match="'c'"):
            join(grades(("a", "good"), ("c", "bad")), grades(("a", "good")))
        with pytest.raises(GradeSetError, match="'c'"):
            join(grades(("a", "good")), grades(("a", "good"), ("c", "bad")))

    def test_two_sets_of_the_same_size_with_different_items_raise(self) -> None:
        with pytest.raises(GradeSetError):
            join(grades(("a", "good")), grades(("b", "good")))

    def test_a_join_that_raises_is_the_only_way_a_row_goes_missing(self) -> None:
        same = grades(("a", "good"), ("b", "bad"), ("c", "weak"))
        assert len(join(same, list(reversed(same)))) == 3


class TestAgreement:
    joined = join(
        grades(("1", "good"), ("2", "good"), ("3", "weak"), ("4", "bad")),
        grades(("1", "good"), ("2", "weak"), ("3", "weak"), ("4", "good")),
    )

    def test_the_matrix_follows_the_order_of_the_categories(self) -> None:
        result = agreement(self.joined, CATEGORIES)
        assert result.categories == CATEGORIES
        # Rows are the first grader, columns the second.
        assert result.matrix == ((1, 1, 0), (0, 1, 0), (1, 0, 0))
        reordered = agreement(self.joined, ("bad", "weak", "good"))
        assert reordered.matrix == ((0, 0, 1), (0, 1, 0), (0, 1, 1))

    def test_raw_agreement_and_kappa(self) -> None:
        result = agreement(self.joined, CATEGORIES)
        assert result.raw == 0.5
        assert result.kappa == stats.cohen_kappa(result.matrix)
        # Observed 2 of 4. Chance is (2*2 + 1*2 + 1*0) / 16 = 0.375.
        assert result.kappa == pytest.approx((0.5 - 0.375) / (1 - 0.375))

    def test_kappa_is_none_where_the_spec_leaves_it_undefined(self) -> None:
        one_category = join(
            grades(("a", "good"), ("b", "good")), grades(("a", "good"), ("b", "good"))
        )
        result = agreement(one_category, CATEGORIES)
        assert result.raw == 1.0
        assert result.kappa is None

    def test_a_grade_outside_the_categories_raises_whichever_grader_gave_it(self) -> None:
        first_odd = join(grades(("a", "great")), grades(("a", "good")))
        second_odd = join(grades(("a", "good")), grades(("a", "great")))
        for joined in (first_odd, second_odd):
            with pytest.raises(GradeSetError, match="great"):
                agreement(joined, CATEGORIES)

    def test_no_items_or_bad_categories_raise(self) -> None:
        with pytest.raises(GradeSetError):
            agreement([], CATEGORIES)
        with pytest.raises(ValueError):
            agreement(self.joined, [])
        with pytest.raises(ValueError):
            agreement(self.joined, ["good", "good", "weak", "bad"])


class TestCollapsed:
    joined = join(
        grades(("1", "good"), ("2", "weak"), ("3", "bad"), ("4", "good")),
        grades(("1", "weak"), ("2", "good"), ("3", "bad"), ("4", "bad")),
    )

    def test_merging_categories_changes_what_counts_as_agreement(self) -> None:
        full = agreement(self.joined, CATEGORIES)
        two_way = collapsed(self.joined, {"usable": ["good", "weak"], "defective": ["bad"]})
        assert full.raw == 0.25
        assert two_way.categories == ("usable", "defective")
        assert two_way.matrix == ((2, 1), (0, 1))
        assert two_way.raw == 0.75

    def test_a_group_of_one_category_is_the_same_as_that_category(self) -> None:
        identity = collapsed(self.joined, {c: [c] for c in CATEGORIES})
        assert identity == agreement(self.joined, CATEGORIES)

    def test_a_category_in_two_groups_raises(self) -> None:
        with pytest.raises(ValueError, match="more than one group"):
            collapsed(self.joined, {"a": ["good", "weak"], "b": ["weak", "bad"]})

    def test_a_grade_that_equals_a_group_name_but_is_in_no_group_raises(self) -> None:
        odd = join(grades(("1", "usable")), grades(("1", "good")))
        with pytest.raises(GradeSetError, match="usable"):
            collapsed(odd, {"usable": ["good", "weak"], "defective": ["bad"]})

    def test_a_grade_in_no_group_raises(self) -> None:
        with pytest.raises(GradeSetError, match="bad"):
            collapsed(self.joined, {"usable": ["good", "weak"]})


class TestFinalize:
    joined = join(
        grades(("1", "good"), ("2", "weak"), ("3", "bad")),
        grades(("1", "good"), ("2", "good"), ("3", "weak")),
    )

    def test_disagreements_are_the_items_graded_differently(self) -> None:
        assert [d.item for d in disagreements(self.joined)] == ["2", "3"]

    def test_everything_agreed_needs_no_adjudication(self) -> None:
        same = join(grades(("a", "good")), grades(("a", "good")))
        assert disagreements(same) == ()
        assert finalize(same, {}).grades == (Final("a", "good", Source.AGREED),)

    def test_each_item_has_a_grade_and_a_source(self) -> None:
        result = finalize(self.joined, {"2": "weak", "3": "bad"})
        assert result.grades == (
            Final("1", "good", Source.AGREED),
            Final("2", "weak", Source.ADJUDICATED),
            Final("3", "bad", Source.ADJUDICATED),
        )
        assert result.pending == ()

    def test_the_adjudicator_may_choose_a_third_grade(self) -> None:
        assert finalize(self.joined, {"2": "bad", "3": "good"}).grades[1] == Final(
            "2", "bad", Source.ADJUDICATED
        )

    def test_a_disagreement_without_an_adjudication_raises(self) -> None:
        with pytest.raises(GradeSetError, match="'3'"):
            finalize(self.joined, {"2": "weak"})

    def test_partial_leaves_those_items_pending_and_out_of_the_grades(self) -> None:
        result = finalize(self.joined, {"2": "weak"}, partial=True)
        assert [f.item for f in result.grades] == ["1", "2"]
        assert result.pending == ("3",)

    def test_partial_with_nothing_adjudicated(self) -> None:
        result = finalize(self.joined, {}, partial=True)
        assert [f.item for f in result.grades] == ["1"]
        assert result.pending == ("2", "3")

    def test_an_adjudication_for_an_item_the_graders_agreed_on_raises(self) -> None:
        with pytest.raises(GradeSetError, match="agreed"):
            finalize(self.joined, {"1": "bad", "2": "weak", "3": "bad"})

    def test_an_adjudication_for_an_unknown_item_raises_even_when_partial(self) -> None:
        with pytest.raises(GradeSetError, match="unknown"):
            finalize(self.joined, {"9": "bad"}, partial=True)


_ITEMS = st.lists(
    st.tuples(st.sampled_from(CATEGORIES), st.sampled_from(CATEGORIES)), min_size=1, max_size=40
)


def build(pairs: list[tuple[str, str]]) -> tuple[Joined, ...]:
    ids = [f"i{n}" for n in range(len(pairs))]
    return join(
        [Grade(i, a) for i, (a, _) in zip(ids, pairs, strict=True)],
        [Grade(i, b) for i, (_, b) in zip(ids, pairs, strict=True)],
    )


@given(_ITEMS)
def test_the_matrix_counts_every_item_once_and_raw_agreement_is_in_range(
    pairs: list[tuple[str, str]],
) -> None:
    result = agreement(build(pairs), CATEGORIES)
    assert sum(sum(row) for row in result.matrix) == len(pairs)
    assert 0.0 <= result.raw <= 1.0


@given(_ITEMS)
def test_kappa_is_the_same_whichever_grader_is_first(pairs: list[tuple[str, str]]) -> None:
    forward = agreement(build(pairs), CATEGORIES)
    backward = agreement(build([(b, a) for a, b in pairs]), CATEGORIES)
    assert forward.raw == backward.raw
    assert forward.kappa == backward.kappa or forward.kappa == pytest.approx(backward.kappa)


@given(_ITEMS)
def test_merging_categories_never_lowers_raw_agreement(pairs: list[tuple[str, str]]) -> None:
    joined = build(pairs)
    merged = collapsed(joined, {"fine": ["good", "weak"], "bad": ["bad"]})
    assert merged.raw >= agreement(joined, CATEGORIES).raw


@given(_ITEMS)
def test_finalize_keeps_every_item_once_when_the_third_grader_settles_all(
    pairs: list[tuple[str, str]],
) -> None:
    joined = build(pairs)
    settled = finalize(joined, {d.item: "weak" for d in disagreements(joined)})
    assert [f.item for f in settled.grades] == [j.item for j in joined]
    assert sum(f.source is Source.ADJUDICATED for f in settled.grades) == len(disagreements(joined))
