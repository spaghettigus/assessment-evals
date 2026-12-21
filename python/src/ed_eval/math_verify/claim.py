"""`verify_claim`: checks a whole multiple-choice question against its claim."""

from __future__ import annotations

from collections.abc import Sequence

from .check import Outcome, check_detailed
from .model import CheckStatus, ClaimResult, ClaimStatus, Limits, Reason, Relation

_WHITESPACE = frozenset(
    "\t\n\r \u00a0\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u202f\u3000"
)


def verify_claim(
    relation: Relation,
    given: str,
    options: Sequence[str],
    key: int,
    stem: str | None = None,
    limits: Limits | None = None,
) -> ClaimResult:
    """Decide whether the option at `key` is correct and no other option is also correct.

    `key` outside `options` is a caller bug and raises `ValueError`.
    """
    if not 0 <= key < len(options):
        raise ValueError(f"key {key} is not an index into {len(options)} options")
    if stem is not None and _squash(given) not in _squash(stem):
        return ClaimResult(ClaimStatus.SKIPPED, Reason.GIVEN_NOT_IN_STEM)

    limits = limits or Limits()
    outcomes = [check_detailed(relation, given, option, limits) for option in options]
    key_outcome = outcomes[key]
    if key_outcome.result.status is CheckStatus.NO_MATCH:
        return ClaimResult(ClaimStatus.REJECTED, Reason.KEY_DOES_NOT_MATCH)

    others = [o for i, o in enumerate(outcomes) if i != key]
    if any(_is_second_correct(relation, key_outcome, o) for o in others):
        return ClaimResult(ClaimStatus.REJECTED, Reason.SECOND_CORRECT_OPTION)
    if key_outcome.result.status is CheckStatus.SKIPPED:
        return ClaimResult(ClaimStatus.SKIPPED, Reason.KEY_SKIPPED)
    if any(o.result.status is CheckStatus.SKIPPED for o in others):
        return ClaimResult(ClaimStatus.SKIPPED, Reason.OPTION_SKIPPED)
    return ClaimResult(ClaimStatus.VERIFIED)


def _is_second_correct(relation: Relation, key: Outcome, other: Outcome) -> bool:
    if other.result.status is not CheckStatus.MATCH:
        return False
    # `x = 3` beside the key `x = ±3` is an incomplete answer, not a second correct one.
    incomplete = (
        relation is Relation.SOLUTION
        and key.result.status is CheckStatus.MATCH
        and other.solution_count < key.solution_count
    )
    return not incomplete


def _squash(text: str) -> str:
    return "".join(c for c in text if c not in _WHITESPACE)
