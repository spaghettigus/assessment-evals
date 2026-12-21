"""Reads an expression string into a syntax tree and evaluates the tree to a polynomial.

Sums and products are stored flat and signs as a parity, so only parentheses nest. The
depth of every recursion here is therefore bounded by `Limits.max_depth`.
"""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from .model import Limits, Reason, Skip
from .poly import Arithmetic, Poly, variable

_DIGITS = "0123456789"
_LETTERS = "abcdefghijklmnopqrstuvwxyz"
_ALLOWED = frozenset(_DIGITS + _LETTERS + " +-*/^().")


@dataclass(frozen=True, slots=True)
class Num:
    digits: str
    decimals: str = ""


@dataclass(frozen=True, slots=True)
class Var:
    name: str


@dataclass(frozen=True, slots=True)
class Neg:
    """An odd run of minus signs. An even run is dropped by the parser."""

    operand: Node


@dataclass(frozen=True, slots=True)
class Pow:
    base: Node
    exponent: int


@dataclass(frozen=True, slots=True)
class Sum:
    first: Node
    rest: tuple[tuple[str, Node], ...]  # ("+" | "-", term)


@dataclass(frozen=True, slots=True)
class Product:
    """Juxtaposition and `*` are both `*`. A divisor is a single unary, so `/` never chains up."""

    first: Node
    rest: tuple[tuple[str, Node], ...]  # ("*" | "/", operand)


Node = Num | Var | Neg | Pow | Sum | Product

_Token = tuple[str, str]  # (kind, text); kind is "num", "var" or "op"


def check_length(text: str, limits: Limits) -> None:
    if len(text) > limits.max_input_chars:
        raise Skip(Reason.LIMIT_INPUT_CHARS)


def check_characters(text: str, extra: str = "") -> None:
    if not _ALLOWED.union(extra).issuperset(text):
        raise Skip(Reason.UNREADABLE)


def letters(text: str) -> frozenset[str]:
    return frozenset(c for c in text if "a" <= c <= "z")


def check_letters(found: frozenset[str], limits: Limits, alphabet: frozenset[str] | None) -> None:
    """Reading step 3. `alphabet` is the letters of `given`, or None when reading `given` itself."""
    if alphabet is None:
        if len(found) > limits.max_variables:
            raise Skip(Reason.LIMIT_VARIABLES)
    elif not found <= alphabet:
        raise Skip(Reason.UNREADABLE)


def _tokenize(text: str) -> list[_Token]:
    tokens: list[_Token] = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == " ":
            i += 1
        elif ch in _DIGITS:
            j = i
            while j < len(text) and text[j] in _DIGITS:
                j += 1
            if j < len(text) and text[j] == ".":
                k = j + 1
                while k < len(text) and text[k] in _DIGITS:
                    k += 1
                if k == j + 1:
                    raise Skip(Reason.UNREADABLE)
                j = k
            tokens.append(("num", text[i:j]))
            i = j
        elif ch in _LETTERS:
            tokens.append(("var", ch))
            i += 1
        elif ch in "+-*/^()":
            tokens.append(("op", ch))
            i += 1
        else:
            raise Skip(Reason.UNREADABLE)
    return tokens


class _Parser:
    def __init__(self, tokens: list[_Token], limits: Limits) -> None:
        self._tokens = tokens
        self._limits = limits
        self._pos = 0

    def parse(self) -> Node:
        node = self._expr(0)
        if self._pos != len(self._tokens):
            raise Skip(Reason.UNREADABLE)
        return node

    def _peek(self) -> _Token | None:
        return self._tokens[self._pos] if self._pos < len(self._tokens) else None

    def _peek_op(self, *ops: str) -> str | None:
        token = self._peek()
        return token[1] if token and token[0] == "op" and token[1] in ops else None

    def _starts_factor(self) -> bool:
        token = self._peek()
        return token is not None and (token[0] == "var" or token == ("op", "("))

    def _expr(self, depth: int) -> Node:
        first = self._term(depth)
        rest: list[tuple[str, Node]] = []
        while (op := self._peek_op("+", "-")) is not None:
            self._pos += 1
            rest.append((op, self._term(depth)))
        return Sum(first, tuple(rest)) if rest else first

    def _term(self, depth: int) -> Node:
        first = self._unary(depth)
        rest: list[tuple[str, Node]] = []
        while (token := self._peek()) is not None:
            if op := self._peek_op("*", "/"):
                self._pos += 1
                rest.append((op, self._unary(depth)))
                if op == "/" and self._starts_factor():
                    raise Skip(Reason.AMBIGUOUS_DIVISION)
            elif self._starts_factor():
                rest.append(("*", self._power(depth)))
            elif token[0] == "num":
                raise Skip(Reason.UNREADABLE)
            else:
                break
        return Product(first, tuple(rest)) if rest else first

    def _unary(self, depth: int) -> Node:
        negative = False
        while sign := self._peek_op("-", "+"):
            self._pos += 1
            negative ^= sign == "-"
        operand = self._power(depth)
        return Neg(operand) if negative else operand

    def _power(self, depth: int) -> Node:
        base = self._atom(depth)
        if not self._peek_op("^"):
            return base
        self._pos += 1
        token = self._peek()
        if token is None or token[0] != "num" or "." in token[1]:
            raise Skip(Reason.UNREADABLE)
        self._pos += 1
        exponent = int(token[1])
        if exponent > self._limits.max_exponent:
            raise Skip(Reason.LIMIT_EXPONENT)
        return Pow(base, exponent)

    def _atom(self, depth: int) -> Node:
        token = self._peek()
        if token is None:
            raise Skip(Reason.UNREADABLE)
        kind, text = token
        if kind == "num":
            self._pos += 1
            whole, _, decimals = text.partition(".")
            return Num(whole, decimals)
        if kind == "var":
            self._pos += 1
            return Var(text)
        if text != "(":
            raise Skip(Reason.UNREADABLE)
        if depth + 1 > self._limits.max_depth:
            raise Skip(Reason.LIMIT_DEPTH)
        self._pos += 1
        inner = self._expr(depth + 1)
        if not self._peek_op(")"):
            raise Skip(Reason.UNREADABLE)
        self._pos += 1
        return inner


def parse(text: str, limits: Limits) -> Node:
    return _Parser(_tokenize(text), limits).parse()


def evaluate(node: Node, arithmetic: Arithmetic) -> Poly:
    match node:
        case Num(digits, decimals):
            # `max_input_chars` is at most 4096, below the length at which `int` refuses digits.
            return arithmetic.bounded_constant(
                Fraction(int(digits + decimals), 10 ** len(decimals))
            )
        case Var(name):
            return arithmetic.bounded(variable(name))
        case Neg(operand):
            return arithmetic.neg(evaluate(operand, arithmetic))
        case Pow(base, exponent):
            return arithmetic.power(evaluate(base, arithmetic), exponent)
        case Sum(first, rest):
            total = evaluate(first, arithmetic)
            for op, term in rest:
                term_value = evaluate(term, arithmetic)
                total = (
                    arithmetic.add(total, term_value)
                    if op == "+"
                    else arithmetic.sub(total, term_value)
                )
            return total
        case Product(first, rest):
            result = evaluate(first, arithmetic)
            for op, operand in rest:
                other = evaluate(operand, arithmetic)
                if op == "*":
                    result = arithmetic.mul(result, other)
                else:
                    result = arithmetic.divide_by_constant(result, other)
            return result


def read_tree(text: str, limits: Limits, alphabet: frozenset[str] | None) -> tuple[Node, Poly]:
    """Apply the five reading steps to one expression."""
    check_length(text, limits)
    check_characters(text)
    check_letters(letters(text), limits, alphabet)
    node = parse(text, limits)
    return node, evaluate(node, Arithmetic(limits))


__all__ = [
    "Neg",
    "Node",
    "Num",
    "Pow",
    "Product",
    "Sum",
    "Var",
    "check_characters",
    "check_length",
    "check_letters",
    "evaluate",
    "letters",
    "parse",
    "read_tree",
]
