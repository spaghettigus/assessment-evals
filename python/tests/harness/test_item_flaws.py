"""One test per row of the `item_flaws` table, and the boundaries a reviewer would ask about."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ed_eval.harness import Flaw, FlawKind, Item, lint


def item(
    stem: str = "Which planet is closest to the sun?",
    options: tuple[str, ...] = ("Mercury", "Venus", "Earth", "Mars"),
    key: tuple[int, ...] = (0,),
) -> Item:
    return Item("q1", stem, options, key)


def kinds(flaws: list[Flaw]) -> list[FlawKind]:
    return [f.kind for f in flaws]


def test_a_clean_item_has_no_flaw() -> None:
    assert lint(item()) == []


class TestMalformed:
    @pytest.mark.parametrize(
        "bad",
        [
            item(options=("only one",)),
            item(options=()),
            item(options=("a", "  ", "c")),
            item(options=("a", "", "c")),
            item(key=()),
            item(key=(4,)),
            item(key=(-1,)),
            item(key=(0, 9)),
        ],
        ids=[
            "one option",
            "no options",
            "blank option",
            "empty option",
            "empty key",
            "high",
            "negative",
            "one bad",
        ],
    )
    def test_each_condition(self, bad: Item) -> None:
        assert kinds(lint(bad)) == [FlawKind.MALFORMED]

    def test_is_reported_alone(self) -> None:
        # This item also has a duplicate option and a template leak, and none of that is reported.
        bad = item(stem="{{x}} is NOT", options=("a", "a", " "), key=(0,))
        assert kinds(lint(bad)) == [FlawKind.MALFORMED]

    def test_the_last_valid_index_is_not_malformed(self) -> None:
        assert lint(item(key=(3,))) == []

    def test_two_options_are_enough(self) -> None:
        assert lint(item(options=("true", "false"), key=(1,))) == []


class TestDuplicateOption:
    def test_equal_after_trimming_and_lowercasing(self) -> None:
        assert kinds(lint(item(options=("Mercury", " mercury ", "Earth")))) == [
            FlawKind.DUPLICATE_OPTION
        ]

    def test_different_options_are_fine(self) -> None:
        assert lint(item(options=("1/2", "1/3", "1/4"))) == []

    def test_is_reported_once_however_many_repeat(self) -> None:
        flaws = lint(item(options=("a", "a", "a", "b")))
        assert kinds(flaws) == [FlawKind.DUPLICATE_OPTION]
        assert "1, 2" in flaws[0].note


class TestLengthCue:
    long = "A much longer correct answer than the rest"  # 42 characters

    def test_flags_a_long_correct_option(self) -> None:
        assert kinds(lint(item(options=(self.long, "short", "brief", "terse")))) == [
            FlawKind.LENGTH_CUE
        ]

    def test_a_ratio_alone_does_not_flag_yes_against_no(self) -> None:
        # "Yes" is twice the mean of the others, and a gap of 1.5 characters is no cue.
        assert lint(item(options=("Yes", "No", "N"), key=(0,))) == []

    def test_a_gap_alone_does_not_flag_long_options(self) -> None:
        options = ("a" * 60, "b" * 45, "c" * 45)
        assert lint(item(options=options, key=(0,))) == []

    def test_ratio_boundary_is_exclusive(self) -> None:
        # Mean of the others is 20. 30 is exactly 1.5 times the mean and 10 above it.
        exact = ("a" * 30, "b" * 20, "c" * 20)
        assert lint(item(options=exact, key=(0,)), min_gap=0) == []
        assert kinds(lint(item(options=("a" * 31, "b" * 20, "c" * 20), key=(0,)), min_gap=0)) == [
            FlawKind.LENGTH_CUE
        ]

    def test_gap_boundary_is_exclusive(self) -> None:
        # Others average 4. The correct option is over 1.5 times that, and its gap is 10, then 11.
        assert lint(item(options=("a" * 14, "bbbb", "cccc"), key=(0,))) == []
        assert kinds(lint(item(options=("a" * 15, "bbbb", "cccc"), key=(0,)))) == [
            FlawKind.LENGTH_CUE
        ]

    def test_lengths_are_trimmed(self) -> None:
        padded = (" " * 20 + "a" * 5 + " " * 20, "bbbb", "cccc")
        assert lint(item(options=padded, key=(0,))) == []

    def test_lengths_are_code_points(self) -> None:
        face = "\N{GRINNING FACE}"
        # Eight emoji are eight code points but 32 bytes and 16 UTF-16 units, which would be a cue.
        assert lint(item(options=(face * 8, "bbbb", "cccc"), key=(0,))) == []
        assert kinds(lint(item(options=(face * 15, "bbbb", "cccc"), key=(0,)))) == [
            FlawKind.LENGTH_CUE
        ]

    def test_two_correct_options_are_not_checked(self) -> None:
        assert lint(item(options=(self.long, self.long + "!", "short", "brief"), key=(0, 1))) == []

    def test_needs_at_least_two_other_options(self) -> None:
        assert lint(item(options=(self.long, "short"), key=(0,))) == []

    def test_a_repeated_key_index_is_one_correct_option(self) -> None:
        flawed = item(options=(self.long, "short", "brief"), key=(0, 0))
        assert kinds(lint(flawed)) == [FlawKind.LENGTH_CUE]

    def test_parameters_are_used(self) -> None:
        options = ("a" * 20, "b" * 10, "c" * 10)
        assert lint(item(options=options, key=(0,))) == []
        assert kinds(lint(item(options=options, key=(0,)), ratio=1.2, min_gap=5)) == [
            FlawKind.LENGTH_CUE
        ]

    @pytest.mark.parametrize(("ratio", "min_gap"), [(0, 10), (-1, 10), (1.5, -1)])
    def test_bad_parameters_raise(self, ratio: float, min_gap: int) -> None:
        with pytest.raises(ValueError):
            lint(item(), ratio=ratio, min_gap=min_gap)


class TestCatchAllOption:
    @pytest.mark.parametrize(
        "text",
        [
            "All of the above",
            "none of the above",
            "ALL OF THESE",
            "None of these",
            "None of the above.",
            "  all of the above  ",
        ],
    )
    def test_each_phrase(self, text: str) -> None:
        assert kinds(lint(item(options=("Mercury", "Venus", text)))) == [FlawKind.CATCH_ALL_OPTION]

    @pytest.mark.parametrize(
        "text", ["All of the above!", "None of the above..", "Both of the above", "All of them"]
    )
    def test_other_text_is_fine(self, text: str) -> None:
        assert lint(item(options=("Mercury", "Venus", text))) == []

    def test_only_one_full_stop_is_removed(self) -> None:
        assert lint(item(options=("Mercury", "Venus", "none of these.."))) == []


class TestNegativeStem:
    @pytest.mark.parametrize(
        "stem",
        [
            "Which is not a planet?",
            "Which is Not a planet?",
            "Everything except Mars is rocky.",
            "Except for Mars, which is rocky?",
            "Which is NOT a planet, if not Mars?",
        ],
    )
    def test_flags_a_word_that_is_not_in_capitals(self, stem: str) -> None:
        assert kinds(lint(item(stem=stem))) == [FlawKind.NEGATIVE_STEM]

    @pytest.mark.parametrize(
        "stem",
        ["Which is NOT a planet?", "Which is EXCEPT a planet?", "NOT and EXCEPT both appear"],
    )
    def test_capitals_are_the_accepted_form(self, stem: str) -> None:
        assert lint(item(stem=stem)) == []

    @pytest.mark.parametrize(
        "stem",
        [
            "Which one cannot be seen?",
            "Which is nothing like Earth?",
            "Which is an exception?",
            "Which is notable?",
            "Which is not_a_word?",
        ],
    )
    def test_only_the_whole_word_counts(self, stem: str) -> None:
        assert lint(item(stem=stem)) == []

    def test_punctuation_around_the_word_still_counts(self) -> None:
        assert kinds(lint(item(stem="Which is (not) a planet?"))) == [FlawKind.NEGATIVE_STEM]


class TestTemplateLeak:
    @pytest.mark.parametrize(
        ("stem", "options"),
        [
            ("Which is {{name}}?", ("Mercury", "Venus")),
            ("Which is closest?", ("Mercury", "{{option_two}}")),
            ("Which is {{}} closest?", ("Mercury", "Venus")),
            ("Which is {{ name with spaces }}?", ("Mercury", "Venus")),
            ("Which is {{multi\nline}}?", ("Mercury", "Venus")),
        ],
    )
    def test_flags_a_placeholder(self, stem: str, options: tuple[str, ...]) -> None:
        assert kinds(lint(item(stem=stem, options=options))) == [FlawKind.TEMPLATE_LEAK]

    @pytest.mark.parametrize(
        "stem",
        [
            "Which is {name}?",
            "Which is {{name}?",
            "Which is {{a{b}}?",
            "Which is }}name{{?",
            "Which is { {name} }?",
        ],
    )
    def test_other_braces_are_fine(self, stem: str) -> None:
        assert lint(item(stem=stem)) == []


def test_every_flaw_that_applies_is_reported_in_table_order() -> None:
    flawed = Item(
        "q",
        "Which is not {{x}} planet?",
        ("a" * 40, "a" * 40 + " ", "None of the above"),
        (0,),
    )
    # The two long options are equal after trimming, and no other option is long enough to be a cue.
    assert kinds(lint(flawed)) == [
        FlawKind.DUPLICATE_OPTION,
        FlawKind.CATCH_ALL_OPTION,
        FlawKind.NEGATIVE_STEM,
        FlawKind.TEMPLATE_LEAK,
    ]
    cue = Item(
        "q", "Which is not {{x}} planet?", ("b" * 60, "short", "brief", "all of these"), (0,)
    )
    assert kinds(lint(cue)) == [
        FlawKind.LENGTH_CUE,
        FlawKind.CATCH_ALL_OPTION,
        FlawKind.NEGATIVE_STEM,
        FlawKind.TEMPLATE_LEAK,
    ]


_TEXT = st.text(max_size=30)
_ITEMS = st.builds(
    Item,
    st.text(max_size=10),
    _TEXT,
    st.lists(_TEXT, max_size=6).map(tuple),
    st.lists(st.integers(-2, 8), max_size=3).map(tuple),
)


@given(_ITEMS)
def test_lint_never_raises_and_malformed_is_always_alone(candidate: Item) -> None:
    flaws = lint(candidate)
    if FlawKind.MALFORMED in kinds(flaws):
        assert len(flaws) == 1


@given(_ITEMS)
def test_flaws_come_in_table_order_with_no_kind_twice(candidate: Item) -> None:
    order = list(FlawKind)
    positions = [order.index(k) for k in kinds(lint(candidate))]
    assert positions == sorted(set(positions))


@given(
    st.lists(
        st.text(alphabet="abcdefgh", min_size=5, max_size=5), min_size=2, max_size=5, unique=True
    )
)
def test_equal_length_distinct_words_never_flag(words: list[str]) -> None:
    assert lint(Item("q", "Pick one.", tuple(words), (0,))) == []
