"""Public value types for `math_verify`: limits, reasons and results."""

from __future__ import annotations

from dataclasses import dataclass, fields
from enum import StrEnum

MAX_INPUT_CHARS_CEILING = 4096
MAX_DEPTH_CEILING = 100


@dataclass(frozen=True, slots=True)
class Limits:
    """Size limits for untrusted input. Each field matches a key in the spec."""

    max_input_chars: int = 256
    max_depth: int = 32
    max_exponent: int = 32
    max_number_bits: int = 256
    max_variables: int = 3
    max_degree: int = 16
    max_terms: int = 128

    def __post_init__(self) -> None:
        """A limit outside its range is a caller mistake. The ceilings bound the call stack."""
        for field in fields(self):
            value = getattr(self, field.name)
            if type(value) is not int or value < 0:
                raise ValueError(f"{field.name} must be a non-negative integer")
        if self.max_input_chars > MAX_INPUT_CHARS_CEILING:
            raise ValueError(f"max_input_chars must be at most {MAX_INPUT_CHARS_CEILING}")
        if self.max_depth > MAX_DEPTH_CEILING:
            raise ValueError(f"max_depth must be at most {MAX_DEPTH_CEILING}")


class Relation(StrEnum):
    VALUE = "value"
    EQUIVALENT = "equivalent"
    REDUCED = "reduced"
    FACTORED = "factored"
    SOLUTION = "solution"


class Reason(StrEnum):
    UNREADABLE = "unreadable"
    AMBIGUOUS_DIVISION = "ambiguous_division"
    DIVISION_BY_VARIABLE = "division_by_variable"
    DIVISION_BY_ZERO = "division_by_zero"
    NOT_NUMERIC = "not_numeric"
    NOT_AN_EQUATION = "not_an_equation"
    INCOMPLETE_ASSIGNMENT = "incomplete_assignment"
    DIFFERENT_VALUE = "different_value"
    NOT_REDUCED = "not_reduced"
    NOT_FULLY_FACTORED = "not_fully_factored"
    CANNOT_DECIDE_FACTOR = "cannot_decide_factor"
    GIVEN_NOT_IN_STEM = "given_not_in_stem"
    KEY_DOES_NOT_MATCH = "key_does_not_match"
    SECOND_CORRECT_OPTION = "second_correct_option"
    KEY_SKIPPED = "key_skipped"
    OPTION_SKIPPED = "option_skipped"
    LIMIT_INPUT_CHARS = "limit:input_chars"
    LIMIT_DEPTH = "limit:depth"
    LIMIT_EXPONENT = "limit:exponent"
    LIMIT_NUMBER_BITS = "limit:number_bits"
    LIMIT_VARIABLES = "limit:variables"
    LIMIT_DEGREE = "limit:degree"
    LIMIT_TERMS = "limit:terms"


class CheckStatus(StrEnum):
    MATCH = "match"
    NO_MATCH = "no_match"
    SKIPPED = "skipped"


class ClaimStatus(StrEnum):
    VERIFIED = "verified"
    REJECTED = "rejected"
    SKIPPED = "skipped"


@dataclass(frozen=True, slots=True)
class CheckResult:
    """`reason` is None exactly when `status` is a match."""

    status: CheckStatus
    reason: Reason | None = None


@dataclass(frozen=True, slots=True)
class ClaimResult:
    """`reason` is None exactly when `status` is verified."""

    status: ClaimStatus
    reason: Reason | None = None


class Skip(Exception):
    """Raised inside the package when a string cannot be decided. Never crosses the public API."""

    def __init__(self, reason: Reason) -> None:
        super().__init__(reason.value)
        self.reason = reason
