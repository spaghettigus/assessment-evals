"""A limit outside its range is a caller error, which the vectors cannot express."""

from __future__ import annotations

import pytest

from ed_eval.math_verify import Limits


@pytest.mark.parametrize(
    "bad",
    [
        {"max_input_chars": 4097},
        {"max_depth": 101},
        {"max_exponent": -1},
        {"max_terms": -1},
        {"max_depth": 1.5},
        {"max_depth": True},
    ],
)
def test_out_of_range_limit_is_a_caller_error(bad: dict[str, float]) -> None:
    with pytest.raises(ValueError):
        Limits(**bad)


def test_ceilings_themselves_are_allowed() -> None:
    Limits(max_input_chars=4096, max_depth=100)
