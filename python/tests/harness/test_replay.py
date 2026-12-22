"""Normalizing, recording and replaying, including every failure the spec lists."""

from __future__ import annotations

import copy

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ed_eval.harness import (
    Fixture,
    FixtureExhausted,
    FixtureMismatch,
    Json,
    JsonObject,
    Mode,
    Recorder,
    Replayer,
    Turn,
    UnknownLabel,
    normalize,
)

UUID_A = "123e4567-e89b-42d3-a456-426614174000"
UUID_B = "00000000-0000-4000-8000-000000000000"


class TestNormalize:
    def test_uuid(self) -> None:
        assert normalize({"id": UUID_A}) == {"id": "<uuid:0>"}

    @pytest.mark.parametrize(
        "text",
        [
            "2025-03-01T10:20:30Z",
            "2025-03-01T10:20:30.123456+01:00",
            "2025-03-01T10:20:30-0500",
            "2025-03-01T10:20",
        ],
    )
    def test_iso_time(self, text: str) -> None:
        assert normalize([text]) == ["<time:0>"]

    @pytest.mark.parametrize(
        "text",
        [
            "2025-03-01",
            "10:20:30",
            "2025-03-01 10:20:30",
            "at 2025-03-01T10:20:30Z",
            "2025-03-01T10:20:30Z!",
        ],
    )
    def test_a_time_inside_other_text_or_without_a_date_is_left_alone(self, text: str) -> None:
        assert normalize([text]) == [text]

    def test_seed_under_the_key_seed(self) -> None:
        assert normalize({"seed": 42, "other": 42}) == {"seed": "<seed:0>", "other": 42}

    def test_a_seed_that_is_large_is_still_a_seed(self) -> None:
        assert normalize({"seed": 10**13}) == {"seed": "<seed:0>"}

    def test_only_an_integer_seed_counts(self) -> None:
        payload: JsonObject = {"seed": "forty-two", "x": {"seed": 1.5}, "y": {"seed": True}}
        assert normalize(payload) == payload

    def test_a_list_under_seed_is_not_a_seed(self) -> None:
        assert normalize({"seed": [1, 2]}) == {"seed": [1, 2]}

    def test_epoch_milliseconds_boundary(self) -> None:
        assert normalize([10**12 - 1, 10**12, 1_700_000_000_000]) == [
            10**12 - 1,
            "<epoch_ms:0>",
            "<epoch_ms:1>",
        ]

    def test_negative_floats_and_bools_are_left_alone(self) -> None:
        payload: list[Json] = [-(10**13), 1e15, True, False, None, 0]
        assert normalize(payload) == payload

    def test_bytes_need_a_mime_type_beside_them(self) -> None:
        image = {"mime_type": "image/png", "data": "iVBORw0KGgo="}
        assert normalize(image) == {"mime_type": "image/png", "data": "<bytes:0>"}
        assert normalize({"data": "iVBORw0KGgo="}) == {"data": "iVBORw0KGgo="}
        assert normalize({"mime_type": "image/png", "other": "iVBORw0KGgo="}) == {
            "mime_type": "image/png",
            "other": "iVBORw0KGgo=",
        }

    def test_a_number_already_in_the_payload_is_never_given_to_another_value(self) -> None:
        assert normalize({"a": "<uuid:0>", "b": UUID_A}) == {"a": "<uuid:0>", "b": "<uuid:1>"}
        assert normalize({"a": UUID_A, "b": "<uuid:0>", "c": UUID_B}) == {
            "a": "<uuid:1>",
            "b": "<uuid:0>",
            "c": "<uuid:2>",
        }

    def test_reserving_numbers_keeps_normalize_idempotent(self) -> None:
        once = normalize({"a": "<uuid:0>", "b": UUID_A, "c": [UUID_B, "<seed:0>"], "seed": 4})
        assert normalize(once) == once

    def test_a_string_that_is_already_a_placeholder_is_left_alone(self) -> None:
        payload: JsonObject = {"mime_type": "image/png", "data": "<epoch_ms:0>", "x": "<uuid:3>"}
        assert normalize(payload) == payload

    def test_a_uuid_under_data_is_a_uuid_because_that_row_comes_first(self) -> None:
        image = {"mime_type": "image/png", "data": UUID_A}
        assert normalize(image) == {"mime_type": "image/png", "data": "<uuid:0>"}

    def test_bytes_apply_only_to_the_key_data(self) -> None:
        image: JsonObject = {"mime_type": "image/png", "data": {"data": "abc"}, "name": "abc"}
        assert normalize(image) == image

    def test_a_uuid_inside_a_longer_string_is_left_alone(self) -> None:
        text = f"user {UUID_A} asked"
        assert normalize([text, f"{UUID_A} "]) == [text, f"{UUID_A} "]

    def test_an_uppercase_uuid_is_left_alone(self) -> None:
        assert normalize([UUID_A.upper()]) == [UUID_A.upper()]

    def test_the_same_value_gets_the_same_placeholder(self) -> None:
        assert normalize([UUID_A, UUID_B, UUID_A, UUID_B]) == [
            "<uuid:0>",
            "<uuid:1>",
            "<uuid:0>",
            "<uuid:1>",
        ]

    def test_numbers_start_at_zero_for_each_kind(self) -> None:
        payload = {"a": UUID_A, "seed": 7, "b": UUID_B, "t": "2025-03-01T10:20:30Z", "ms": 10**12}
        assert normalize(payload) == {
            "a": "<uuid:0>",
            "seed": "<seed:0>",
            "b": "<uuid:1>",
            "t": "<time:0>",
            "ms": "<epoch_ms:0>",
        }

    def test_numbering_is_depth_first_in_key_order(self) -> None:
        payload = {"z": [UUID_A, {"y": UUID_B}], "a": UUID_B}
        assert normalize(payload) == {"z": ["<uuid:0>", {"y": "<uuid:1>"}], "a": "<uuid:1>"}

    def test_key_order_changes_the_numbering(self) -> None:
        first = normalize({"a": UUID_A, "b": UUID_B})
        second = normalize({"b": UUID_B, "a": UUID_A})
        assert first != second

    def test_a_string_and_an_integer_with_the_same_digits_are_different_values(self) -> None:
        assert normalize({"seed": 5, "ms": [10**12, str(10**12)]}) == {
            "seed": "<seed:0>",
            "ms": ["<epoch_ms:0>", str(10**12)],
        }

    def test_the_input_is_not_changed(self) -> None:
        payload: JsonObject = {"id": UUID_A, "inner": [{"seed": 3}]}
        before = copy.deepcopy(payload)
        normalize(payload)
        assert payload == before

    def test_a_value_that_is_not_json_raises(self) -> None:
        with pytest.raises(TypeError):
            normalize({"x": object()})  # type: ignore[dict-item]


_LEAVES = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(-(10**15), 10**15),
    st.floats(allow_nan=False, allow_infinity=False),
    st.text(max_size=8),
    st.uuids().map(str),
    st.datetimes().map(lambda d: d.isoformat() + "Z"),
)
_JSON: st.SearchStrategy[Json] = st.recursive(
    _LEAVES,
    lambda inner: st.one_of(
        st.lists(inner, max_size=4),
        st.dictionaries(
            st.sampled_from(["seed", "data", "mime_type", "a", "b"]), inner, max_size=4
        ),
    ),
    max_leaves=12,
)


@given(_JSON)
def test_normalize_is_idempotent(payload: Json) -> None:
    once = normalize(payload)
    assert normalize(once) == once


@given(_JSON)
def test_normalize_never_changes_the_shape(payload: Json) -> None:
    def shape(value: Json) -> Json:
        if isinstance(value, list):
            return [shape(v) for v in value]
        if isinstance(value, dict):
            return {k: shape(v) for k, v in value.items()}
        return None

    assert shape(normalize(payload)) == shape(payload)


def turn(label: str, request: JsonObject, response: JsonObject) -> Turn:
    return Turn(label, request, response)


def test_a_recorder_collects_turns_in_order() -> None:
    recorder = Recorder(lambda request: {"echo": request["n"]})
    assert recorder("first", {"n": 1}) == {"echo": 1}
    assert recorder("second", {"n": 2}) == {"echo": 2}
    assert recorder.fixture.turns == (
        turn("first", {"n": 1}, {"echo": 1}),
        turn("second", {"n": 2}, {"echo": 2}),
    )


def test_a_recorder_keeps_what_was_sent_even_if_the_caller_changes_it_later() -> None:
    recorder = Recorder(lambda request: {"ok": True})
    request: JsonObject = {"items": [1]}
    response = recorder("x", request)
    request["items"] = [2]
    response["ok"] = False
    assert recorder.fixture.turns[0] == turn("x", {"items": [1]}, {"ok": True})


def test_a_model_that_raises_records_nothing() -> None:
    def broken(request: JsonObject) -> JsonObject:
        raise TimeoutError

    recorder = Recorder(broken)
    with pytest.raises(TimeoutError):
        recorder("x", {})
    assert recorder.fixture.turns == ()


FIXTURE = Fixture(
    (
        turn("ask", {"q": "What is 2 + 2?", "n": 1}, {"a": "4"}),
        turn("ask", {"q": "What is 3 + 3?", "n": 2}, {"a": "6"}),
        turn("other", {"q": "hello"}, {"a": "hi"}),
    )
)


class TestReplay:
    def test_serves_each_label_in_the_order_recorded(self) -> None:
        replayer = Replayer(FIXTURE, Mode.EXACT)
        assert replayer("ask", {"q": "What is 2 + 2?", "n": 1}) == {"a": "4"}
        assert replayer("other", {"q": "hello"}) == {"a": "hi"}
        assert replayer("ask", {"q": "What is 3 + 3?", "n": 2}) == {"a": "6"}

    def test_the_mode_has_no_default(self) -> None:
        with pytest.raises(TypeError):
            Replayer(FIXTURE)  # type: ignore[call-arg]

    def test_an_unknown_label_lists_the_known_ones(self) -> None:
        with pytest.raises(UnknownLabel) as caught:
            Replayer(FIXTURE, Mode.EXACT)("nope", {})
        assert caught.value.known == ["ask", "other"]
        assert "'ask', 'other'" in str(caught.value)

    def test_an_exhausted_label_raises(self) -> None:
        replayer = Replayer(FIXTURE, Mode.STRUCTURAL)
        replayer("other", {"q": "hello"})
        with pytest.raises(FixtureExhausted):
            replayer("other", {"q": "hello"})

    def test_an_empty_fixture_knows_no_label(self) -> None:
        with pytest.raises(UnknownLabel):
            Replayer(Fixture(()), Mode.EXACT)("ask", {})

    def test_a_changed_word_is_a_mismatch_with_a_diff(self) -> None:
        replayer = Replayer(FIXTURE, Mode.EXACT)
        with pytest.raises(FixtureMismatch) as caught:
            replayer("ask", {"q": "What is 2 plus 2?", "n": 1})
        diff = caught.value.diff
        assert '-  "q": "What is 2 + 2?"' in diff
        assert '+  "q": "What is 2 plus 2?"' in diff
        assert diff.startswith("--- recorded\n+++ actual")

    def test_the_diff_does_not_show_a_difference_that_was_forgiven(self) -> None:
        recorded = Fixture((turn("x", {"id": UUID_A, "text": "one"}, {}),))
        with pytest.raises(FixtureMismatch) as caught:
            Replayer(recorded, Mode.EXACT)("x", {"id": UUID_B, "text": "two"})
        assert "uuid" in caught.value.diff
        assert UUID_B not in caught.value.diff

    def test_a_mismatch_does_not_use_up_the_turn(self) -> None:
        replayer = Replayer(FIXTURE, Mode.EXACT)
        with pytest.raises(FixtureMismatch):
            replayer("other", {"q": "goodbye"})
        assert replayer("other", {"q": "hello"}) == {"a": "hi"}

    def test_a_response_cannot_be_changed_through_the_fixture(self) -> None:
        replayer = Replayer(FIXTURE, Mode.EXACT)
        replayer("other", {"q": "hello"})["a"] = "changed"
        assert Replayer(FIXTURE, Mode.EXACT)("other", {"q": "hello"}) == {"a": "hi"}

    def test_volatile_values_may_differ_in_exact_mode(self) -> None:
        recorded = Fixture(
            (turn("x", {"id": UUID_A, "seed": 1, "at": "2025-03-01T10:20:30Z"}, {"ok": 1}),)
        )
        later = {"id": UUID_B, "seed": 99, "at": "2026-01-01T00:00:00Z"}
        assert Replayer(recorded, Mode.EXACT)("x", later) == {"ok": 1}

    def test_a_volatile_value_that_is_used_twice_must_still_be_the_same_twice(self) -> None:
        recorded = Fixture((turn("x", {"a": UUID_A, "b": UUID_A}, {}),))
        with pytest.raises(FixtureMismatch):
            Replayer(recorded, Mode.EXACT)("x", {"a": UUID_A, "b": UUID_B})

    def test_exact_mode_tells_apart_values_python_treats_as_equal(self) -> None:
        for recorded, actual in [(1, 1.0), (1, True), (0, False), (0, None)]:
            fixture = Fixture((turn("x", {"v": recorded}, {}),))
            with pytest.raises(FixtureMismatch):
                Replayer(fixture, Mode.EXACT)("x", {"v": actual})

    def test_exact_mode_ignores_key_order(self) -> None:
        fixture = Fixture((turn("x", {"a": 1, "b": 2}, {"ok": 1}),))
        assert Replayer(fixture, Mode.EXACT)("x", {"b": 2, "a": 1}) == {"ok": 1}


class TestStructural:
    recorded = Fixture(
        (
            turn(
                "x",
                {"text": "one", "n": 3, "flag": True, "none": None, "list": ["a", "b"]},
                {"ok": 1},
            ),
        )
    )

    def replay(self, request: JsonObject) -> JsonObject:
        return Replayer(self.recorded, Mode.STRUCTURAL)("x", request)

    def request(self, **changes: Json) -> JsonObject:
        return {"text": "one", "n": 3, "flag": True, "none": None, "list": ["a", "b"]} | changes

    def test_strings_may_differ(self) -> None:
        assert self.replay(self.request(text="another", list=["c", "d"])) == {"ok": 1}

    @pytest.mark.parametrize(
        "changes",
        [
            {"n": 4},
            {"n": "3"},
            {"flag": False},
            {"flag": 1},
            {"none": "x"},
            {"text": 5},
            {"list": ["a"]},
            {"list": ["a", "b", "c"]},
            {"list": ["a", 1]},
            {"list": {"0": "a"}},
        ],
    )
    def test_everything_else_must_match(self, changes: JsonObject) -> None:
        with pytest.raises(FixtureMismatch):
            self.replay(self.request(**changes))

    def test_the_keys_must_match(self) -> None:
        extra = {**self.request(), "more": 1}
        missing = {k: v for k, v in self.request().items() if k != "n"}
        for request in (extra, missing):
            with pytest.raises(FixtureMismatch):
                self.replay(request)

    def test_an_integer_equal_to_a_float_is_the_same_number(self) -> None:
        assert self.replay(self.request(n=3.0)) == {"ok": 1}

    @pytest.mark.parametrize(
        "request_",
        [
            {"seed": "any words at all"},
            {"seed": UUID_A},
            {"seed": "<epoch_ms:0>"},
            {"seed": None},
        ],
    )
    def test_a_seed_replaced_by_something_else_is_a_mismatch(self, request_: JsonObject) -> None:
        fixture = Fixture((turn("x", {"seed": 5}, {"ok": 1}),))
        with pytest.raises(FixtureMismatch):
            Replayer(fixture, Mode.STRUCTURAL)("x", request_)

    def test_an_epoch_replaced_by_text_is_a_mismatch_and_by_another_epoch_is_not(self) -> None:
        fixture = Fixture((turn("x", {"at": 1_700_000_000_000}, {"ok": 1}),))
        with pytest.raises(FixtureMismatch):
            Replayer(fixture, Mode.STRUCTURAL)("x", {"at": "yesterday"})
        assert Replayer(fixture, Mode.STRUCTURAL)("x", {"at": 1_800_000_000_000}) == {"ok": 1}

    def test_a_text_value_replaced_by_a_placeholder_shaped_one_is_a_mismatch(self) -> None:
        fixture = Fixture((turn("x", {"name": "plain"}, {"ok": 1}),))
        with pytest.raises(FixtureMismatch):
            Replayer(fixture, Mode.STRUCTURAL)("x", {"name": UUID_A})

    def test_volatile_values_are_forgiven_here_too(self) -> None:
        fixture = Fixture((turn("x", {"seed": 1}, {"ok": 1}),))
        assert Replayer(fixture, Mode.STRUCTURAL)("x", {"seed": 2}) == {"ok": 1}


class TestFixtureJson:
    def test_round_trip(self) -> None:
        assert Fixture.from_json(FIXTURE.to_json()) == FIXTURE

    @pytest.mark.parametrize(
        "bad",
        [
            {},
            {"turns": "no"},
            {"turns": ["no"]},
            {"turns": [{"label": "x", "request": {}}]},
            {"turns": [{"label": 1, "request": {}, "response": {}}]},
            {"turns": [{"label": "x", "request": [], "response": {}}]},
        ],
    )
    def test_a_malformed_fixture_raises(self, bad: JsonObject) -> None:
        with pytest.raises(ValueError):
            Fixture.from_json(bad)


@given(st.lists(st.tuples(st.sampled_from("abc"), st.integers()), max_size=8))
def test_a_replay_of_a_recording_returns_every_response_in_order(
    calls: list[tuple[str, int]],
) -> None:
    recorder = Recorder(lambda request: {"double": request["n"] * 2})  # type: ignore[operator]
    expected = [recorder(label, {"n": n}) for label, n in calls]
    replayer = Replayer(recorder.fixture, Mode.EXACT)
    assert [replayer(label, {"n": n}) for label, n in calls] == expected
