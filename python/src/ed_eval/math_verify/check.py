"""`check`: decides whether one option satisfies a claim made about `given`."""

from __future__ import annotations

import re
from dataclasses import dataclass
from fractions import Fraction
from itertools import product
from math import gcd, isqrt

from .model import CheckResult, CheckStatus, Limits, Reason, Relation, Skip
from .parse import (
    Neg,
    Node,
    Num,
    Pow,
    Product,
    check_characters,
    check_length,
    check_letters,
    evaluate,
    letters,
    parse,
    read_tree,
)
from .poly import Arithmetic, Poly

_LOWEST_TERMS = re.compile(r"-?[0-9]+(?:/[0-9]+)?")
_PLUS_MINUS = "\u00b1"
_OR = re.compile(r"(?<![a-z])or(?![a-z])")
_ASSIGNMENT_SEPARATOR = re.compile(r",|(?<![a-z])and(?![a-z])")
_SEPARATORS = re.compile(rf"[=,{_PLUS_MINUS}]|(?<![a-z])(?:or|and)(?![a-z])")


@dataclass(frozen=True, slots=True)
class Outcome:
    """A check result plus, for `solution`, how many distinct solutions the option names."""

    result: CheckResult
    solution_count: int = 0


def _match(solution_count: int = 0) -> Outcome:
    return Outcome(CheckResult(CheckStatus.MATCH), solution_count)


def _no_match(reason: Reason, solution_count: int = 0) -> Outcome:
    return Outcome(CheckResult(CheckStatus.NO_MATCH, reason), solution_count)


def _skipped(reason: Reason) -> Outcome:
    return Outcome(CheckResult(CheckStatus.SKIPPED, reason))


def check(relation: Relation, given: str, option: str, limits: Limits | None = None) -> CheckResult:
    """Return match, no_match or skipped for `option` under `relation` to `given`."""
    return check_detailed(relation, given, option, limits or Limits()).result


def check_detailed(relation: Relation, given: str, option: str, limits: Limits) -> Outcome:
    try:
        return _dispatch(relation, given, option, limits)
    except Skip as skip:
        return _skipped(skip.reason)


def _dispatch(relation: Relation, given: str, option: str, limits: Limits) -> Outcome:
    if relation is Relation.SOLUTION:
        return _solution(given, option, limits)
    # `given` is read in full before the option is looked at.
    _, expected = read_tree(given, limits, None)
    tree, actual = read_tree(option, limits, letters(given))
    match relation:
        case Relation.EQUIVALENT:
            return _match() if actual == expected else _no_match(Reason.DIFFERENT_VALUE)
        case Relation.VALUE:
            return _value(expected, actual)
        case Relation.REDUCED:
            return _reduced(expected, actual, option)
        case _:
            return _factored(expected, tree, actual, limits)


def _numbers(expected: Poly, actual: Poly) -> tuple[Fraction, Fraction]:
    if not (expected.is_constant and actual.is_constant):
        raise Skip(Reason.NOT_NUMERIC)
    return expected.constant, actual.constant


def _value(expected: Poly, actual: Poly) -> Outcome:
    want, got = _numbers(expected, actual)
    return _match() if want == got else _no_match(Reason.DIFFERENT_VALUE)


def _reduced(expected: Poly, actual: Poly, option: str) -> Outcome:
    want, got = _numbers(expected, actual)
    if want != got:
        return _no_match(Reason.DIFFERENT_VALUE)
    text = option.replace(" ", "")
    if not _LOWEST_TERMS.fullmatch(text):
        return _no_match(Reason.NOT_REDUCED)
    numerator, _, denominator = text.partition("/")
    if denominator and (int(denominator) <= 1 or gcd(int(numerator), int(denominator)) != 1):
        return _no_match(Reason.NOT_REDUCED)
    return _match()


# --- factored -------------------------------------------------------------------------------


def _unsigned(node: Node) -> Node:
    while isinstance(node, Neg):
        node = node.operand
    return node


def _operands(node: Node, out: list[Node | None]) -> None:
    """Rules 1, 2 and 5: flatten nested products, ignore signs, and mark a division as undecided."""
    node = _unsigned(node)
    if not isinstance(node, Product):
        out.append(node)
    elif any(op == "/" for op, _ in node.rest):
        out.append(None)
    else:
        _operands(node.first, out)
        for _, operand in node.rest:
            _operands(operand, out)


def _expand_power(operand: Node | None, out: list[Node | None]) -> None:
    """Rule 4: a power contributes its base, and a base that is a product its operands."""
    if isinstance(operand, Pow):
        inner: list[Node | None] = []
        _operands(operand.base, inner)
        for part in inner:
            _expand_power(part, out)
    else:
        out.append(operand)


def _factored(expected: Poly, tree: Node, whole: Poly, limits: Limits) -> Outcome:
    if whole != expected:
        return _no_match(Reason.DIFFERENT_VALUE)
    operands: list[Node | None] = []
    _operands(tree, operands)
    if isinstance(operands[0], Num):
        del operands[0]
    arithmetic = Arithmetic(limits)
    factors: list[Node | None] = []
    for operand in operands:
        _expand_power(operand, factors)
    reducible = undecided = False
    for operand in factors:
        if operand is None:
            undecided = True
            continue
        poly = evaluate(operand, arithmetic)
        verdict = None if poly.is_constant else _classify(poly)
        reducible |= verdict is True
        undecided |= verdict is None
    if reducible:
        return _no_match(Reason.NOT_FULLY_FACTORED)
    return _skipped(Reason.CANNOT_DECIDE_FACTOR) if undecided else _match()


def _classify(poly: Poly) -> bool | None:
    """True if reducible, False if irreducible, None if the rules cannot say."""
    if any(c.denominator != 1 for c in poly.terms.values()):
        return None
    divisor = 0
    for coeff in poly.terms.values():
        divisor = gcd(divisor, abs(coeff.numerator))
    if divisor > 1:
        return True
    if poly.degree == 1:
        return False
    if poly.degree == 2 and len(poly.variables) == 1:
        (name,) = poly.variables
        a, b, c = (int(poly.terms.get(m, Fraction(0))) for m in _quadratic_monomials(name))
        discriminant = b * b - 4 * a * c
        return discriminant >= 0 and isqrt(discriminant) ** 2 == discriminant
    return None


def _quadratic_monomials(name: str) -> tuple[tuple[tuple[str, int], ...], ...]:
    return (((name, 2),), ((name, 1),), ())


# --- solution -------------------------------------------------------------------------------

_Assignment = tuple[str | None, str, bool]  # (name, value text, written with ±)


def _solution(given: str, option: str, limits: Limits) -> Outcome:
    check_length(given, limits)
    check_characters(given, "=")
    alphabet = letters(given)
    check_letters(alphabet, limits, None)
    if given.count("=") != 1:
        raise Skip(Reason.NOT_AN_EQUATION)
    arithmetic = Arithmetic(limits)
    # Both sides are parsed before either is evaluated, because a parsing fault decides first.
    left, right = [parse(side, limits) for side in given.split("=")]
    equation = arithmetic.sub(evaluate(left, arithmetic), evaluate(right, arithmetic))

    # Step 1 measures the option as written, and reads what remains after the separators go.
    check_length(option, limits)
    stripped = _SEPARATORS.sub(" ", option)
    check_characters(stripped)
    check_letters(letters(stripped), limits, alphabet)
    alternatives = [
        [_split_assignment(segment) for segment in _ASSIGNMENT_SEPARATOR.split(alternative)]
        for alternative in _OR.split(option)
    ]
    values = [
        [_read_value(text, limits, arithmetic) for _, text, _ in assignments]
        for assignments in alternatives
    ]

    names = equation.variables
    distinct: set[tuple[tuple[str, Fraction], ...]] = set()
    for assignments, numbers in zip(alternatives, values, strict=True):
        assigned = [_name(name, names) for name, _, _ in assignments]
        if len(set(assigned)) != len(assigned) or set(assigned) != names:
            raise Skip(Reason.INCOMPLETE_ASSIGNMENT)
        choices = [
            (v, -v) if signed else (v,)
            for v, (_, _, signed) in zip(numbers, assignments, strict=True)
        ]
        distinct.update(
            tuple(sorted(zip(assigned, chosen, strict=True))) for chosen in product(*choices)
        )
    # Substitution is exact and unlimited: the limits already bound the equation and each value.
    for assignment in distinct:
        if equation.evaluate(dict(assignment)) != 0:
            return _no_match(Reason.DIFFERENT_VALUE, len(distinct))
    return _match(len(distinct))


def _split_assignment(segment: str) -> _Assignment:
    target, equals, value = segment.partition("=")
    name: str | None = None
    if equals:
        name = target.strip(" ")
        if "=" in value or len(name) != 1 or not "a" <= name <= "z":
            raise Skip(Reason.UNREADABLE)
    else:
        value = segment
    value = value.strip(" ")
    signed = value.startswith(_PLUS_MINUS)
    if signed:
        value = value[1:]
    if not value.strip(" "):
        raise Skip(Reason.UNREADABLE)
    return name, value, signed


def _read_value(text: str, limits: Limits, arithmetic: Arithmetic) -> Fraction:
    value = evaluate(parse(text, limits), arithmetic)
    if not value.is_constant:
        raise Skip(Reason.NOT_NUMERIC)
    return value.constant


def _name(name: str | None, names: frozenset[str]) -> str:
    """A bare value stands for the equation's variable only when it has exactly one."""
    if name is not None:
        return name
    if len(names) != 1:
        raise Skip(Reason.INCOMPLETE_ASSIGNMENT)
    return next(iter(names))


__all__ = ["Outcome", "check", "check_detailed"]
