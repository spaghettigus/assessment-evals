"""Soft checks count and never fail anything."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ed_eval.harness import Note, Rate, SoftOutcome, note, rates

MET, MISSED, SKIPPED = SoftOutcome.MET, SoftOutcome.MISSED, SoftOutcome.SKIPPED


def test_note_records_the_observation() -> None:
    assert note("judge_ok", MISSED, "too long") == Note("judge_ok", MISSED, "too long")
    assert note("judge_ok", MET).detail == ""


def test_the_outcome_may_be_given_as_text() -> None:
    assert note("x", "skipped").outcome is SKIPPED  # type: ignore[arg-type]
    with pytest.raises(ValueError):
        note("x", "maybe")  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "name", ["a|b", "|", "line\nbreak", "line\rbreak", "x\u2028y", "trailing\n", ""]
)
def test_a_name_may_not_contain_a_bar_or_a_line_break_or_be_empty(name: str) -> None:
    with pytest.raises(ValueError):
        note(name, MET)


def test_other_punctuation_and_spaces_are_fine() -> None:
    assert note("judge: wording (v2), 100%", MET).name == "judge: wording (v2), 100%"


def test_rates_count_each_outcome_by_name() -> None:
    notes = [
        note("a", MET),
        note("a", MET),
        note("a", MISSED),
        note("a", SKIPPED),
        note("b", MISSED),
    ]
    assert rates(notes) == {"a": Rate("a", 2, 1, 1), "b": Rate("b", 0, 1, 0)}


def test_the_miss_rate_is_missed_over_evaluated() -> None:
    assert Rate("a", 3, 1, 0).miss_rate == 0.25
    assert Rate("a", 0, 4, 0).miss_rate == 1.0
    assert Rate("a", 4, 0, 0).miss_rate == 0.0


def test_a_skipped_check_is_not_in_the_denominator() -> None:
    assert Rate("a", 3, 1, 100).miss_rate == 0.25


def test_nothing_evaluated_gives_no_rate() -> None:
    assert Rate("a", 0, 0, 0).miss_rate is None
    assert Rate("a", 0, 0, 5).miss_rate is None
    assert rates([note("a", SKIPPED)])["a"].miss_rate is None


def test_no_notes_give_no_rates() -> None:
    assert rates([]) == {}


def test_names_come_out_in_sorted_order() -> None:
    assert list(rates([note("b", MET), note("a", MET), note("c", MET)])) == ["a", "b", "c"]


_NOTES = st.lists(
    st.builds(
        note,
        st.sampled_from(["a", "b", "c"]),
        st.sampled_from(list(SoftOutcome)),
    )
)


@given(_NOTES)
def test_a_miss_rate_is_between_zero_and_one_or_none(notes: list[Note]) -> None:
    for rate in rates(notes).values():
        assert rate.miss_rate is None or 0.0 <= rate.miss_rate <= 1.0


@given(_NOTES)
def test_every_note_is_counted_exactly_once(notes: list[Note]) -> None:
    total = sum(r.met + r.missed + r.skipped for r in rates(notes).values())
    assert total == len(notes)


@given(_NOTES, st.randoms(use_true_random=False))
def test_the_order_of_the_notes_does_not_matter(notes: list[Note], rng: object) -> None:
    shuffled = list(notes)
    rng.shuffle(shuffled)  # type: ignore[attr-defined]
    assert rates(shuffled) == rates(notes)
