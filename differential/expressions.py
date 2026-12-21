"""Exact polynomials, and expressions written as strings in many equivalent spellings."""

from __future__ import annotations

import random
from fractions import Fraction
from itertools import product as cross
from typing import Any

# ---------------------------------------------------------------------------------------------
# Exact polynomials, used to build expressions that are equal on purpose.
# ---------------------------------------------------------------------------------------------

VARS = "xyz"
Mono = tuple[int, int, int]
Poly = dict[Mono, Fraction]
ONE: Mono = (0, 0, 0)


def p_add(a: Poly, b: Poly, sign: int = 1) -> Poly:
    out = dict(a)
    for mono, coef in b.items():
        total = out.get(mono, Fraction(0)) + sign * coef
        if total:
            out[mono] = total
        else:
            out.pop(mono, None)
    return out


def p_mul(a: Poly, b: Poly) -> Poly:
    out: Poly = {}
    for (m1, c1), (m2, c2) in cross(a.items(), b.items()):
        mono = (m1[0] + m2[0], m1[1] + m2[1], m1[2] + m2[2])
        out[mono] = out.get(mono, Fraction(0)) + c1 * c2
    return {m: c for m, c in out.items() if c}


def p_pow(a: Poly, n: int) -> Poly:
    out: Poly = {ONE: Fraction(1)}
    for _ in range(n):
        out = p_mul(out, a)
    return out


def p_const(c: Fraction) -> Poly:
    return {ONE: c} if c else {}


# An expression is a tuple: ("n", Fraction) a decimal-exact literal, ("v", index), ("par", e),
# ("neg", e), ("pow", e, int), ("prod", [e]), ("div", e, e), ("sum", [(sign, e)]).
Node = tuple[Any, ...]


def num(c: int | Fraction) -> Node:
    return ("n", Fraction(c))


def var(i: int) -> Node:
    return ("v", i)


def to_poly(node: Node) -> Poly:
    kind = node[0]
    if kind == "n":
        return p_const(node[1])
    if kind == "v":
        mono = [0, 0, 0]
        mono[node[1]] = 1
        return {(mono[0], mono[1], mono[2]): Fraction(1)}
    if kind == "par":
        return to_poly(node[1])
    if kind == "neg":
        return {m: -c for m, c in to_poly(node[1]).items()}
    if kind == "pow":
        return p_pow(to_poly(node[1]), node[2])
    if kind == "prod":
        out: Poly = {ONE: Fraction(1)}
        for factor in node[1]:
            out = p_mul(out, to_poly(factor))
        return out
    if kind == "div":
        den = to_poly(node[2])
        if list(den) != [ONE]:
            raise ZeroDivisionError("divisor is not a nonzero constant")
        scale = Fraction(1) / den[ONE]
        return {m: c * scale for m, c in to_poly(node[1]).items()}
    out = {}
    for sign, term in node[1]:
        out = p_add(out, to_poly(term), sign)
    return out


# ---------------------------------------------------------------------------------------------
# Writing an expression as a string, in many equivalent spellings.
# ---------------------------------------------------------------------------------------------

ATOM, POWER, UNARY, TERM, SUM = 4, 3, 2, 1, 0


def literal(rng: random.Random, c: Fraction) -> str:
    if c.denominator == 1:
        text = str(c.numerator)
        roll = rng.random()
        if roll < 0.04:
            text = "0" * rng.randint(1, 2) + text
        elif roll < 0.08:
            text += "." + "0" * rng.randint(1, 2)
        return text
    for places in range(1, 5):
        scaled = c * 10**places
        if scaled.denominator == 1:
            whole, rest = divmod(scaled.numerator, 10**places)
            return f"{whole}.{rest:0{places}d}"
    raise ValueError(f"{c} has no finite decimal")


def render(rng: random.Random, node: Node, spaced: bool) -> tuple[str, int]:
    """The expression's text and its precedence, so a parent knows when to add parentheses."""
    kind = node[0]
    if kind == "n":
        return literal(rng, node[1]), ATOM
    if kind == "v":
        return VARS[node[1]], ATOM
    if kind == "par":
        return "(" + render(rng, node[1], spaced)[0] + ")", ATOM
    if kind == "neg":
        text, prec = render(rng, node[1], spaced)
        if prec < UNARY or (prec == TERM and rng.random() < 0.7):
            text = f"({text})"
        return "-" + text, UNARY
    if kind == "pow":
        text, prec = render(rng, node[1], spaced)
        if prec < ATOM:
            text = f"({text})"
        exponent = str(node[2]) if rng.random() > 0.05 else "0" + str(node[2])
        return text + (" ^ " if spaced and rng.random() < 0.5 else "^") + exponent, POWER
    if kind == "div":
        top, top_prec = render(rng, node[1], spaced)
        bottom, bottom_prec = render(rng, node[2], spaced)
        if top_prec < TERM:
            top = f"({top})"
        if bottom_prec < UNARY:
            bottom = f"({bottom})"
        return top + (" / " if spaced else "/") + bottom, TERM
    if kind == "prod":
        factors = node[1]
        text = ""
        for index, factor in enumerate(factors):
            piece, prec = render(rng, factor, spaced)
            last = index == len(factors) - 1
            # A quotient followed by another factor would read as `1/2x`, which is ambiguous.
            wrap = (
                prec < TERM
                or (factor[0] == "div" and not last)
                or (factor[0] == "neg" and index > 0)
            )
            if wrap:
                piece = f"({piece})"
            if index:
                glue_ok = piece[0].isalpha() or piece[0] == "("
                if glue_ok and rng.random() < 0.65:
                    text += " " if spaced and rng.random() < 0.5 else ""
                else:
                    text += " * " if spaced else "*"
            text += piece
        return text, TERM
    out = ""
    for index, (sign, term) in enumerate(node[1]):
        piece, prec = render(rng, term, spaced)
        if prec < TERM:
            piece = f"({piece})"
        if index == 0:
            out = ("-" if sign < 0 else "+" if rng.random() < 0.04 else "") + piece
        elif sign < 0:
            out += (" - " if spaced else "-") + piece
        else:
            out += (" + " if spaced else "+") + piece
    return out, SUM


def text_of(rng: random.Random, node: Node) -> str:
    return render(rng, node, rng.random() < 0.6)[0]


def prod(factors: list[Node]) -> Node:
    return factors[0] if len(factors) == 1 else ("prod", factors)


def coefficient(c: Fraction) -> Node:
    """A non-negative number as a literal when it is a finite decimal, otherwise a quotient."""
    if decimal(c):
        return num(c)
    return ("div", num(c.numerator), num(c.denominator))


def decimal(c: Fraction) -> bool:
    """Whether `c` is written exactly by `literal`, which allows four decimal places."""
    return (c * 10**4).denominator == 1


def term_node(rng: random.Random, c: Fraction, mono: Mono) -> Node:
    """One term with a non-negative coefficient, spelled one of several ways."""
    letters: list[Node] = []
    order = [i for i in range(3) if mono[i]]
    if rng.random() < 0.3:
        rng.shuffle(order)
    for i in order:
        if mono[i] > 1 and rng.random() < 0.2:
            letters += [var(i)] * mono[i]
        elif mono[i] > 1:
            letters.append(("pow", var(i), mono[i]))
        else:
            letters.append(var(i))
    c = abs(c)
    if not letters:
        return coefficient(c)
    if c == 1:
        return prod(letters)
    if c.denominator == 1:
        return prod([num(c), *letters])
    roll = rng.random()
    if roll < 0.3:
        return ("div", prod([num(c.numerator), *letters]), num(c.denominator))
    if roll < 0.55:
        return prod([("par", ("div", num(c.numerator), num(c.denominator))), *letters])
    if roll < 0.8 and decimal(c):
        return prod([num(c), *letters])
    return prod([*letters, ("par", ("div", num(c.numerator), num(c.denominator)))])


def poly_node(rng: random.Random, p: Poly) -> Node:
    """A sum with its terms in a random order. The zero polynomial is the literal 0."""
    if not p:
        return num(0)
    items = list(p.items())
    rng.shuffle(items)
    return ("sum", [(1 if c > 0 else -1, term_node(rng, c, m)) for m, c in items])


def rand_coef(rng: random.Random, fractions: bool) -> Fraction:
    if fractions and rng.random() < 0.4:
        return Fraction(rng.choice([-1, 1]) * rng.randint(1, 9), rng.choice([2, 3, 4, 5, 6, 8, 10]))
    return Fraction(rng.choice([-1, 1]) * rng.choice([1, 1, 2, 3, 4, 5, 6, 9]))


def rand_poly(
    rng: random.Random, nvars: int, max_degree: int, max_terms: int, fractions: bool = False
) -> Poly:
    p: Poly = {}
    for _ in range(rng.randint(1, max_terms)):
        mono = [0, 0, 0]
        for _ in range(rng.randint(0, max_degree)):
            mono[rng.randrange(nvars)] += 1
        p = p_add(p, {(mono[0], mono[1], mono[2]): rand_coef(rng, fractions)})
    return p or {ONE: Fraction(1)}


def near_miss(rng: random.Random, p: Poly) -> Poly:
    """A polynomial that differs from `p` in one small way a careless writer might produce."""
    for _ in range(8):
        q = dict(p)
        monos = sorted(q)
        pick = rng.randrange(6)
        if pick == 0 and monos:
            m = rng.choice(monos)
            q[m] = q[m] + rng.choice([Fraction(1), Fraction(-1), Fraction(1, 2)])
        elif pick == 1 and monos:
            m = rng.choice(monos)
            q[m] = -q[m]
        elif pick == 2 and monos:
            m = rng.choice(monos)
            c = q.pop(m)
            i = rng.randrange(3)
            moved = list(m)
            moved[i] += rng.choice([1, 1, -1]) if moved[i] else 1
            q = p_add(q, {(moved[0], moved[1], moved[2]): c})
        elif pick == 3 and len(monos) > 1:
            q.pop(rng.choice(monos))
        elif pick == 4:
            m = rng.choice(monos) if monos else ONE
            swapped = (m[1], m[0], m[2])
            q = p_add(q, {m: -p[m]} if m in p else {}) if m in p else q
            q = p_add(q, {swapped: p.get(m, Fraction(1))})
        else:
            q = p_add(q, {ONE: Fraction(rng.choice([1, -1, 2]))})
        q = {m: c for m, c in q.items() if c}
        if q != p:
            return q
    return p_add(p, {ONE: Fraction(1)})
