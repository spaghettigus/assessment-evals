"""Exact polynomials with rational coefficients, and the limit-checked operations on them."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction

from .model import Limits, Reason, Skip

# A monomial is its (variable, exponent) pairs sorted by variable. The empty tuple is the constant.
Monomial = tuple[tuple[str, int], ...]


@dataclass(frozen=True, slots=True)
class Poly:
    terms: Mapping[Monomial, Fraction]

    @property
    def degree(self) -> int:
        return max((sum(e for _, e in m) for m in self.terms), default=0)

    @property
    def variables(self) -> frozenset[str]:
        return frozenset(v for m in self.terms for v, _ in m)

    @property
    def is_constant(self) -> bool:
        return all(not m for m in self.terms)

    @property
    def constant(self) -> Fraction:
        """The value of a constant polynomial. Callers check `is_constant` first."""
        return self.terms.get((), Fraction(0))

    def evaluate(self, values: Mapping[str, Fraction]) -> Fraction:
        total = Fraction(0)
        for monomial, coeff in self.terms.items():
            term = coeff
            for name, exp in monomial:
                term *= values[name] ** exp
            total += term
        return total


def constant(value: Fraction) -> Poly:
    return Poly({(): value} if value else {})


def variable(name: str) -> Poly:
    return Poly({((name, 1),): Fraction(1)})


class Arithmetic:
    """Polynomial operations that apply the size limits after every operation."""

    def __init__(self, limits: Limits) -> None:
        self._limits = limits

    def bounded_constant(self, value: Fraction) -> Poly:
        return self._bounded({(): value})

    def bounded(self, value: Poly) -> Poly:
        return self._bounded(value.terms)

    def add(self, a: Poly, b: Poly) -> Poly:
        merged = dict(a.terms)
        for monomial, coeff in b.terms.items():
            merged[monomial] = merged.get(monomial, Fraction(0)) + coeff
        return self._bounded(merged)

    def neg(self, a: Poly) -> Poly:
        return Poly({m: -c for m, c in a.terms.items()})

    def sub(self, a: Poly, b: Poly) -> Poly:
        return self.add(a, self.neg(b))

    def mul(self, a: Poly, b: Poly) -> Poly:
        if a.terms and b.terms and a.degree + b.degree > self._limits.max_degree:
            raise Skip(Reason.LIMIT_DEGREE)
        return self._bounded(_multiply(a, b).terms)

    def divide_by_constant(self, a: Poly, divisor: Poly) -> Poly:
        if not divisor.is_constant:
            raise Skip(Reason.DIVISION_BY_VARIABLE)
        if not divisor.constant:
            raise Skip(Reason.DIVISION_BY_ZERO)
        factor = 1 / divisor.constant
        return self._bounded({m: c * factor for m, c in a.terms.items()})

    def power(self, base: Poly, exponent: int) -> Poly:
        """Refuse on size before computing; the squarings inside are not checked on their own."""
        limits = self._limits
        if not base.is_constant and base.degree * exponent > limits.max_degree:
            raise Skip(Reason.LIMIT_DEGREE)
        if base.is_constant and exponent:
            value = base.constant
            floor = max(value.numerator.bit_length(), value.denominator.bit_length()) - 1
            if floor * exponent >= limits.max_number_bits:
                raise Skip(Reason.LIMIT_NUMBER_BITS)
        result = constant(Fraction(1))
        remaining = exponent
        while remaining:
            if remaining & 1:
                result = _multiply(result, base)
            remaining >>= 1
            if remaining:
                base = _multiply(base, base)
        return self._bounded(result.terms)

    def _bounded(self, terms: Mapping[Monomial, Fraction]) -> Poly:
        limits = self._limits
        kept = {m: c for m, c in terms.items() if c}
        if not kept and limits.max_number_bits < 1:
            raise Skip(Reason.LIMIT_NUMBER_BITS)  # zero is 0/1, whose denominator has one bit
        if len(kept) > limits.max_terms:
            raise Skip(Reason.LIMIT_TERMS)
        for coeff in kept.values():
            if (
                coeff.numerator.bit_length() > limits.max_number_bits
                or coeff.denominator.bit_length() > limits.max_number_bits
            ):
                raise Skip(Reason.LIMIT_NUMBER_BITS)
        poly = Poly(kept)
        if poly.degree > limits.max_degree:
            raise Skip(Reason.LIMIT_DEGREE)
        return poly


def _multiply(a: Poly, b: Poly) -> Poly:
    product: dict[Monomial, Fraction] = {}
    for ma, ca in a.terms.items():
        for mb, cb in b.terms.items():
            key = _multiply_monomials(ma, mb)
            product[key] = product.get(key, Fraction(0)) + ca * cb
    return Poly({m: c for m, c in product.items() if c})


def _multiply_monomials(a: Monomial, b: Monomial) -> Monomial:
    exponents = dict(a)
    for name, exp in b:
        exponents[name] = exponents.get(name, 0) + exp
    return tuple(sorted(exponents.items()))
