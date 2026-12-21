"""Blind pairwise comparison: the requests, the swap rule, and the summary."""

from __future__ import annotations

import copy
import json

import pytest
from hypothesis import given
from hypothesis import strategies as st

from ed_eval import stats
from ed_eval.harness import (
    Arm,
    JsonObject,
    Judge,
    Order,
    Pair,
    Pairing,
    Summary,
    Winner,
    ask,
    build_pairs,
    reconcile,
)

X, Y = "arm-x-secret", "arm-y-secret"


def arms(task_ids: list[str]) -> tuple[dict[str, str], Arm, Arm]:
    tasks = {t: f"Explain {t}." for t in task_ids}
    return (
        tasks,
        Arm(X, {t: f"x says {t}" for t in task_ids}),
        Arm(Y, {t: f"y says {t}" for t in task_ids}),
    )


class TestBuildPairs:
    def test_two_requests_per_task_that_both_arms_have(self) -> None:
        tasks, arm_x, arm_y = arms(["t1", "t2", "t3"])
        pairing = build_pairs(tasks, arm_x, arm_y, seed=1)
        assert [p.task for p in pairing.pairs] == ["t1", "t2", "t3"]
        assert pairing.unpaired == ()
        assert (pairing.x, pairing.y) == (X, Y)

    def test_a_request_shows_the_task_and_two_labelled_outputs_and_nothing_else(self) -> None:
        tasks, arm_x, arm_y = arms(["t1"])
        first = build_pairs(tasks, arm_x, arm_y, seed=1).pairs[0].first.request
        assert set(first) == {"task", "A", "B"}
        assert first["task"] == "Explain t1."
        assert {first["A"], first["B"]} == {"x says t1", "y says t1"}

    @given(
        st.integers(),
        st.lists(st.text(min_size=1, max_size=5), min_size=1, max_size=6, unique=True),
    )
    def test_no_request_names_an_arm(self, seed: int, ids: list[str]) -> None:
        tasks, arm_x, arm_y = arms(ids)
        for pair in build_pairs(tasks, arm_x, arm_y, seed).pairs:
            for order in (pair.first, pair.second):
                text = json.dumps(order.request)
                assert X not in text
                assert Y not in text

    @given(
        st.integers(),
        st.lists(st.text(min_size=1, max_size=5), min_size=1, max_size=6, unique=True),
    )
    def test_the_second_request_is_the_swap_of_the_first(self, seed: int, ids: list[str]) -> None:
        tasks, arm_x, arm_y = arms(ids)
        for pair in build_pairs(tasks, arm_x, arm_y, seed).pairs:
            assert pair.second.request["A"] == pair.first.request["B"]
            assert pair.second.request["B"] == pair.first.request["A"]
            assert (pair.second.a, pair.second.b) == (pair.first.b, pair.first.a)
            assert {pair.first.a, pair.first.b} == {X, Y}

    def test_the_mapping_from_label_to_arm_is_beside_the_request_and_correct(self) -> None:
        tasks, arm_x, arm_y = arms(["t1", "t2", "t3", "t4"])
        for pair in build_pairs(tasks, arm_x, arm_y, seed=5).pairs:
            outputs = {X: arm_x.outputs[pair.task], Y: arm_y.outputs[pair.task]}
            assert pair.first.request["A"] == outputs[pair.first.a]
            assert pair.first.request["B"] == outputs[pair.first.b]

    def test_the_same_seed_gives_the_same_pairs(self) -> None:
        tasks, arm_x, arm_y = arms([f"t{i}" for i in range(20)])
        assert build_pairs(tasks, arm_x, arm_y, 7) == build_pairs(tasks, arm_x, arm_y, 7)

    def test_the_coin_goes_both_ways_across_tasks_and_across_seeds(self) -> None:
        tasks, arm_x, arm_y = arms([f"t{i}" for i in range(40)])
        firsts = {p.first.a for p in build_pairs(tasks, arm_x, arm_y, 7).pairs}
        assert firsts == {X, Y}
        by_seed = {build_pairs(tasks, arm_x, arm_y, s).pairs[0].first.a for s in range(20)}
        assert by_seed == {X, Y}

    def test_the_same_name_for_both_arms_raises(self) -> None:
        tasks, arm_x, _ = arms(["t1"])
        with pytest.raises(ValueError):
            build_pairs(tasks, arm_x, Arm(X, {"t1": "other"}), seed=1)

    def test_a_task_one_arm_lacks_is_left_out_and_listed(self) -> None:
        tasks, arm_x, _ = arms(["t1", "t2", "t3"])
        arm_y = Arm(Y, {"t1": "y1", "t3": "y3"})
        pairing = build_pairs(tasks, arm_x, arm_y, seed=1)
        assert [p.task for p in pairing.pairs] == ["t1", "t3"]
        assert pairing.unpaired == ("t2",)

    def test_a_missing_output_does_not_change_the_coin_for_other_tasks(self) -> None:
        tasks, arm_x, arm_y = arms(["t1", "t2", "t3"])
        whole = {p.task: p.first.a for p in build_pairs(tasks, arm_x, arm_y, 3).pairs}
        partial = Arm(Y, {k: v for k, v in arm_y.outputs.items() if k != "t2"})
        after = {p.task: p.first.a for p in build_pairs(tasks, arm_x, partial, 3).pairs}
        assert after == {k: v for k, v in whole.items() if k != "t2"}

    def test_a_task_with_no_text_or_no_outputs_gives_no_pair(self) -> None:
        _, arm_x, arm_y = arms(["t1"])
        assert build_pairs({}, arm_x, arm_y, 1).pairs == ()
        assert build_pairs({"t9": "unknown"}, arm_x, arm_y, 1).unpaired == ("t9",)


def order(a: str, b: str, verdict: Winner | None) -> Order:
    return Order({"task": "t", "A": "a", "B": "b"}, a, b, verdict)


def pair(first: Winner | None, second: Winner | None, task: str = "t") -> Pair:
    """First order shows x as A, second shows y as A."""
    return Pair(task, order(X, Y, first), order(Y, X, second))


def summarise(*pairs: Pair) -> Summary:
    return reconcile(Pairing(X, Y, pairs, ()))


class TestReconcile:
    A, B, TIE = Winner.A, Winner.B, Winner.TIE

    def test_both_orders_name_x(self) -> None:
        # x is A in the first order and B in the second.
        summary = summarise(pair(self.A, self.B))
        assert (summary.wins_x, summary.wins_y, summary.ties, summary.disagreed) == (1, 0, 0, 0)

    def test_both_orders_name_y(self) -> None:
        summary = summarise(pair(self.B, self.A))
        assert (summary.wins_x, summary.wins_y, summary.ties, summary.disagreed) == (0, 1, 0, 0)

    def test_both_orders_say_tie(self) -> None:
        summary = summarise(pair(self.TIE, self.TIE))
        assert (summary.wins_x, summary.wins_y, summary.ties, summary.disagreed) == (0, 0, 1, 0)

    @pytest.mark.parametrize(("first", "second"), [(A, TIE), (TIE, A), (B, TIE), (TIE, B)])
    def test_one_tie_and_one_winner_is_a_disagreed_tie(self, first: Winner, second: Winner) -> None:
        summary = summarise(pair(first, second))
        assert (summary.wins_x, summary.wins_y, summary.ties, summary.disagreed) == (0, 0, 1, 1)

    @pytest.mark.parametrize(("first", "second"), [(A, A), (B, B)])
    def test_naming_the_same_slot_names_different_arms_and_is_a_disagreed_tie(
        self, first: Winner, second: Winner
    ) -> None:
        summary = summarise(pair(first, second))
        assert (summary.wins_x, summary.wins_y, summary.ties, summary.disagreed) == (0, 0, 1, 1)

    @pytest.mark.parametrize(
        ("first", "second"), [(None, A), (A, None), (None, None), (None, Winner.TIE)]
    )
    def test_a_missing_verdict_is_an_error_and_in_no_other_count(
        self, first: Winner | None, second: Winner | None
    ) -> None:
        summary = summarise(pair(first, second))
        assert (summary.errors, summary.complete) == (1, 0)
        assert (summary.wins_x, summary.wins_y, summary.ties, summary.disagreed) == (0, 0, 0, 0)
        assert summary.y_win_rate is None
        assert summary.y_win_interval is None
        assert summary.swap_agreement is None

    def test_the_win_rate_is_y_over_complete_tasks_with_a_wilson_interval(self) -> None:
        summary = summarise(
            pair(self.B, self.A, "t1"),
            pair(self.B, self.A, "t2"),
            pair(self.A, self.B, "t3"),
            pair(self.TIE, self.TIE, "t4"),
            pair(None, self.A, "t5"),
        )
        assert (summary.wins_x, summary.wins_y, summary.ties, summary.errors, summary.complete) == (
            1,
            2,
            1,
            1,
            4,
        )
        assert summary.y_win_rate == 0.5
        assert summary.y_win_interval == stats.wilson(2, 4)

    def test_swap_agreement_is_the_share_of_complete_tasks_where_the_orders_agreed(self) -> None:
        summary = summarise(
            pair(self.A, self.B, "t1"),
            pair(self.TIE, self.TIE, "t2"),
            pair(self.A, self.A, "t3"),
            pair(self.A, self.TIE, "t4"),
        )
        assert summary.swap_agreement == 0.5

    def test_position_bias_is_the_share_of_winner_verdicts_that_named_slot_a(self) -> None:
        # Complete tasks are t1, t2 and t4. Verdicts with a winner there: A, B, A. A tie is not
        # counted, and t3 is left out because its second call has no verdict.
        summary = summarise(
            pair(self.A, self.B, "t1"),
            pair(self.A, self.TIE, "t2"),
            pair(self.B, None, "t3"),
            pair(self.TIE, self.TIE, "t4"),
        )
        assert summary.slot_a_share == pytest.approx(2 / 3)

    def test_position_bias_leaves_out_the_surviving_verdict_of_a_task_that_ended_in_error(
        self,
    ) -> None:
        assert summarise(pair(self.A, None)).slot_a_share is None
        summary = summarise(pair(self.A, None, "t1"), pair(self.B, self.A, "t2"))
        assert summary.slot_a_share == 0.5

    def test_no_pairs(self) -> None:
        summary = summarise()
        assert (summary.complete, summary.errors, summary.ties) == (0, 0, 0)
        assert summary.y_win_rate is None
        assert summary.slot_a_share is None

    def test_the_arm_names_come_from_the_pairing(self) -> None:
        summary = summarise()
        assert (summary.x, summary.y) == (X, Y)


class TestAsk:
    def pairing(self) -> Pairing:
        tasks, arm_x, arm_y = arms(["t1", "t2"])
        return build_pairs(tasks, arm_x, arm_y, seed=1)

    def test_every_request_goes_to_the_judge_and_the_answer_is_kept(self) -> None:
        seen: list[JsonObject] = []

        def judge(request: JsonObject) -> JsonObject:
            seen.append(request)
            return {"winner": "tie"}

        asked = ask(self.pairing(), judge)
        assert len(seen) == 4
        assert all(o.verdict is Winner.TIE for p in asked.pairs for o in (p.first, p.second))

    @pytest.mark.parametrize(
        "answer",
        [
            {},
            {"winner": "a"},
            {"winner": "C"},
            {"winner": None},
            {"winner": 1},
            {"winner": ["A"]},
            {"verdict": "A"},
            "A",
            None,
            ["A"],
        ],
    )
    def test_anything_but_a_winner_is_no_verdict(self, answer: object) -> None:
        asked = ask(self.pairing(), lambda request: answer)  # type: ignore[arg-type,return-value]
        assert all(o.verdict is None for p in asked.pairs for o in (p.first, p.second))

    def test_a_call_that_raises_has_no_verdict_and_the_others_still_run(self) -> None:
        calls = 0

        def judge(request: JsonObject) -> JsonObject:
            nonlocal calls
            calls += 1
            if calls == 2:
                raise TimeoutError
            return {"winner": "A"}

        asked = ask(self.pairing(), judge)
        verdicts = [o.verdict for p in asked.pairs for o in (p.first, p.second)]
        assert verdicts == [Winner.A, None, Winner.A, Winner.A]
        assert reconcile(asked).errors == 1

    def test_the_judge_cannot_change_a_request_it_was_given(self) -> None:
        def judge(request: JsonObject) -> JsonObject:
            request["A"] = "tampered"
            return {"winner": "A"}

        pairing = self.pairing()
        # A copy, because `ask` keeps the request objects, and comparing an object with itself
        # proves nothing.
        before = copy.deepcopy([(p.first.request, p.second.request) for p in pairing.pairs])
        asked = ask(pairing, judge)
        assert [(p.first.request, p.second.request) for p in asked.pairs] == before
        assert before[0][0]["A"] != "tampered"

    def test_the_input_is_not_changed(self) -> None:
        pairing = self.pairing()
        ask(pairing, lambda request: {"winner": "A"})
        assert all(o.verdict is None for p in pairing.pairs for o in (p.first, p.second))


def test_a_judge_that_always_names_slot_a_produces_only_disagreed_ties() -> None:
    tasks, arm_x, arm_y = arms([f"t{i}" for i in range(30)])
    always_a: Judge = lambda request: {"winner": "A"}  # noqa: E731
    summary = reconcile(ask(build_pairs(tasks, arm_x, arm_y, seed=2), always_a))
    assert (summary.wins_x, summary.wins_y) == (0, 0)
    assert summary.ties == summary.disagreed == 30
    assert summary.swap_agreement == 0.0
    assert summary.slot_a_share == 1.0


def test_a_judge_that_prefers_one_output_wins_in_both_orders_whatever_the_position() -> None:
    tasks, arm_x, arm_y = arms([f"t{i}" for i in range(30)])

    def prefers_y(request: JsonObject) -> JsonObject:
        return {"winner": "A" if str(request["A"]).startswith("y") else "B"}

    summary = reconcile(ask(build_pairs(tasks, arm_x, arm_y, seed=2), prefers_y))
    assert (summary.wins_x, summary.wins_y, summary.ties) == (0, 30, 0)
    assert summary.y_win_rate == 1.0
    assert summary.swap_agreement == 1.0
    # The preference is for an output and not a position, so slot A is named in half the verdicts.
    assert summary.slot_a_share == 0.5


_VERDICTS = st.sampled_from([Winner.A, Winner.B, Winner.TIE, None])


@given(st.lists(st.tuples(_VERDICTS, _VERDICTS), max_size=30))
def test_the_counts_always_add_up_and_stay_in_range(
    verdicts: list[tuple[Winner | None, Winner | None]],
) -> None:
    summary = summarise(*(pair(a, b, f"t{i}") for i, (a, b) in enumerate(verdicts)))
    assert summary.wins_x + summary.wins_y + summary.ties + summary.errors == len(verdicts)
    assert summary.disagreed <= summary.ties
    assert summary.complete == len(verdicts) - summary.errors
    for share in (summary.y_win_rate, summary.swap_agreement, summary.slot_a_share):
        assert share is None or 0.0 <= share <= 1.0


@given(st.lists(st.tuples(_VERDICTS, _VERDICTS), max_size=30))
def test_swapping_the_arms_swaps_the_wins(
    verdicts: list[tuple[Winner | None, Winner | None]],
) -> None:
    pairs = [pair(a, b, f"t{i}") for i, (a, b) in enumerate(verdicts)]
    forward = reconcile(Pairing(X, Y, tuple(pairs), ()))
    backward = reconcile(Pairing(Y, X, tuple(pairs), ()))
    assert (forward.wins_x, forward.wins_y) == (backward.wins_y, backward.wins_x)
    assert (forward.ties, forward.errors) == (backward.ties, backward.errors)
