"""Checks the answer key of a computed multiple-choice question exactly, with no algebra system.

A string the module cannot read is skipped and never marked wrong; only a parsed, decisive
disagreement is rejected. See `spec/math_verify.md`.
"""

from .check import check
from .claim import verify_claim
from .model import (
    CheckResult,
    CheckStatus,
    ClaimResult,
    ClaimStatus,
    Limits,
    Reason,
    Relation,
)

__all__ = [
    "CheckResult",
    "CheckStatus",
    "ClaimResult",
    "ClaimStatus",
    "Limits",
    "Reason",
    "Relation",
    "check",
    "verify_claim",
]
