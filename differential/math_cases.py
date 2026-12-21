"""Cases for math_verify: a question, its key, and options that nearly are."""

from __future__ import annotations

import random
from collections.abc import Callable
from fractions import Fraction

from common import Input, Item, Json
from expressions import (
    ONE,
    VARS,
    Node,
    Poly,
    coefficient,
    decimal,
    literal,
    near_miss,
    num,
    p_add,
    poly_node,
    prod,
    rand_poly,
    text_of,
    to_poly,
    var,
)

# ---------------------------------------------------------------------------------------------
# math_verify: one generator per kind of question, each returning check and claim inputs.
# ---------------------------------------------------------------------------------------------

WORD_OPTIONS = [
    "two and a half",
    "twelve",
    "12 cm",
    "x squared",
    "about 3",
    "1/2 or so",
    "\u221a2",
    "3\u00b2",
]
RELATIONS = ["value", "equivalent", "reduced", "factored", "solution"]


def fraction_text(rng: random.Random, c: Fraction, reduced: bool = True) -> str:
    """A fraction as an option writer types it, with the near-forms `reduced` must refuse."""
    n, d = c.numerator, c.denominator
    if not reduced:
        k = rng.randint(
            1 if d == 1 else 2, 4
        )  # `4/1` is the same value as 4 and not in lowest terms
        n, d = n * k, d * k
    sign = "-" if n < 0 else ""
    body = f"{abs(n)}" if d == 1 and reduced else f"{abs(n)}/{d}"
    roll = rng.random()
    if roll < 0.08:
        body = body.replace("/", " / ")
    elif roll < 0.12:
        body = "0" + body
    return sign + body


def value_ast(rng: random.Random, depth: int) -> Node:
    """A constant expression with fractions, decimals, powers and nested parentheses."""
    if depth <= 0 or rng.random() < 0.25:
        roll = rng.random()
        if roll < 0.6:
            return num(rng.randint(0, 12))
        if roll < 0.8:
            return num(Fraction(rng.randint(1, 99), rng.choice([10, 100])))
        return ("par", ("div", num(rng.randint(1, 9)), num(rng.randint(2, 9))))
    kind = rng.choice(["sum", "sum", "prod", "div", "pow", "neg", "par"])

    def sub() -> Node:
        return value_ast(rng, depth - 1)

    if kind == "sum":
        return ("sum", [(rng.choice([1, -1]) if i else 1, sub()) for i in range(rng.randint(2, 3))])
    if kind == "prod":
        return ("prod", [sub() for _ in range(rng.randint(2, 3))])
    if kind == "div":
        return ("div", sub(), ("par", sub()) if rng.random() < 0.5 else num(rng.randint(1, 9)))
    if kind == "pow":
        return ("pow", ("par", sub()), rng.randint(0, 3))
    if kind == "neg":
        return ("neg", ("par", sub()))
    return ("par", sub())


def constant_of(node: Node) -> Fraction | None:
    try:
        p = to_poly(node)
    except ZeroDivisionError:
        return None
    return p.get(ONE, Fraction(0)) if set(p) <= {ONE} else None


def value_item(rng: random.Random) -> tuple[str, str, list[str]]:
    """Given an expression, the option that equals it, and options that nearly do."""
    for _ in range(50):
        ast = value_ast(rng, rng.randint(1, 3))
        v = constant_of(ast)
        if v is not None and abs(v.numerator) < 10**9 and v.denominator < 10**6:
            break
    else:
        ast, v = num(3), Fraction(3)
    given = text_of(rng, ast)
    rival = [
        v + 1,
        v - 1,
        v + Fraction(1, 2),
        -v,
        v * 2,
        v / 2 if v else v + 3,
        v + Fraction(1, 10),
    ]
    forms: list[Callable[[Fraction], str]] = [
        lambda c: fraction_text(rng, c),
        lambda c: fraction_text(rng, c, reduced=False),
        lambda c: literal(rng, abs(c)) if decimal(abs(c)) and c >= 0 else fraction_text(rng, c),
        lambda c: (
            text_of(rng, ("sum", [(1, coefficient(abs(c) / 2)), (1, coefficient(abs(c) / 2))]))
            if c > 0
            else fraction_text(rng, c)
        ),
    ]
    key = rng.choice(forms)(v)
    others = [rng.choice(forms)(c) for c in rng.sample(rival, 3)]
    if rng.random() < 0.15:
        others.append(rng.choice(forms)(v))  # a second correct option, in another spelling
    if rng.random() < 0.2:
        others.append(rng.choice(WORD_OPTIONS))
    return given, key, others


def equivalent_item(rng: random.Random) -> tuple[str, str, list[str]]:
    nvars = rng.choice([1, 1, 2, 3])
    roll = rng.random()
    if roll < 0.35:  # the same sum, shuffled and respelled
        p = rand_poly(rng, nvars, rng.randint(1, 4), 5, fractions=rng.random() < 0.3)
        given_node, option_node = poly_node(rng, p), poly_node(rng, p)
    elif roll < 0.8:  # a product and its expansion, in either order
        factors: list[Node] = []
        for _ in range(rng.randint(2, 4)):
            f = rand_poly(rng, nvars, rng.choice([1, 1, 2]), 3, fractions=rng.random() < 0.2)
            node = ("par", poly_node(rng, f))
            factors.append(("pow", node, rng.randint(2, 3)) if rng.random() < 0.2 else node)
        if rng.random() < 0.5:
            factors.insert(0, num(rng.randint(2, 6)))
        shuffled = factors[:]
        rng.shuffle(shuffled)
        p = to_poly(("prod", factors))
        given_node, option_node = ("prod", factors), poly_node(rng, p)
        if rng.random() < 0.3:
            option_node = ("prod", shuffled)
    else:  # a power of a sum, or a constant distributed over a sum
        base = poly_node(rng, rand_poly(rng, nvars, 1, 3))
        k = rng.randint(2, 4)
        scale = num(rng.randint(2, 5))
        given_node = (
            ("prod", [scale, ("pow", ("par", base), k)])
            if rng.random() < 0.5
            else ("pow", ("par", base), k)
        )
        p = to_poly(given_node)
        option_node = poly_node(rng, p)
    given, key = text_of(rng, given_node), text_of(rng, option_node)
    if rng.random() < 0.5:
        given, key = key, given
    others = [text_of(rng, poly_node(rng, near_miss(rng, p))) for _ in range(rng.randint(2, 3))]
    if rng.random() < 0.15:
        others.append(text_of(rng, poly_node(rng, p)))
    if rng.random() < 0.15:
        others.append(rng.choice(WORD_OPTIONS))
    return given, key, others


def quotient(c: Fraction) -> Node:
    return ("div", num(c.numerator), num(c.denominator))


def reduced_item(rng: random.Random) -> tuple[str, str, list[str]]:
    if rng.random() < 0.3:  # the given is an expression that happens to be a fraction
        a, b = (
            Fraction(rng.randint(1, 5), rng.randint(2, 6)),
            Fraction(rng.randint(1, 5), rng.randint(2, 6)),
        )
        node: Node = ("sum", [(1, quotient(a)), (rng.choice([1, -1]), quotient(b))])
        given, c = text_of(rng, node), constant_of(node) or Fraction(1, 2)
    else:
        c = Fraction(rng.randint(-40, 40), rng.choice([1, 1, *range(1, 37)]))
        k = rng.randint(1, 5)
        given = f"{c.numerator * k}/{c.denominator * k}"
    key = fraction_text(rng, c)
    others = [
        fraction_text(rng, c, reduced=False),
        fraction_text(rng, c + 1),
        f"{c.numerator}/{-c.denominator}" if c.denominator > 1 else f"{c.numerator}/1",
        str(float(c)),
        fraction_text(rng, c.limit_denominator(rng.randint(2, 9))),
        f"+{c.numerator}/{c.denominator}",
    ]
    return given, key, rng.sample(others, 3)


FACTOR_POOL: list[tuple[str, str]] = [
    ("x+1", "irreducible"),
    ("x-1", "irreducible"),
    ("2x+3", "irreducible"),
    ("x-y", "irreducible"),
    ("3x-1", "irreducible"),
    ("x+y+1", "irreducible"),
    ("2x+2", "reducible"),
    ("4x-6", "reducible"),
    ("x^2-4", "reducible"),
    ("x^2+2x+1", "reducible"),
    ("x^2+5x+6", "reducible"),
    ("x^2+1", "irreducible"),
    ("x^2+x+1", "irreducible"),
    ("x^2-2", "irreducible"),
    ("x^3-1", "unknown"),
    ("x^2+xy+y^2", "unknown"),
    ("x^2-y^2", "unknown"),
    ("x/2+1/2", "unknown"),
    ("0.5x+1", "unknown"),
    ("x^2y-1", "unknown"),
]


def parse_simple(text: str) -> Poly:
    """Reads the pool above (one of x, y, with + and -, powers, no spaces) into a polynomial."""
    p: Poly = {}
    sign, buf = 1, ""
    for ch in text + "+":
        if ch in "+-" and buf:
            p = p_add(p, _term(buf), sign)
            buf = ""
        if ch == "-":
            sign = -1
        elif ch == "+":
            sign = 1
        else:
            buf += ch
    return p


def _term(text: str) -> Poly:
    divisor = Fraction(1)
    if "/" in text and text.index("/") > 0 and not text[0].isdigit():
        text, _, tail = text.partition("/")  # `x/2`
        divisor = Fraction(tail)
    coef, mono, i = "", [0, 0, 0], 0
    while i < len(text) and (text[i].isdigit() or text[i] in "./"):
        coef += text[i]
        i += 1
    while i < len(text):
        v = VARS.index(text[i])
        i += 1
        e = 1
        if i < len(text) and text[i] == "^":
            e = int(text[i + 1])
            i += 2
        mono[v] += e
    return {(mono[0], mono[1], mono[2]): (Fraction(coef) if coef else Fraction(1)) / divisor}


def factored_item(rng: random.Random) -> tuple[str, str, list[str]]:
    chosen = rng.sample(FACTOR_POOL, rng.randint(1, 3))
    if rng.random() < 0.5:
        chosen = [rng.choice(FACTOR_POOL[:6]) for _ in range(rng.randint(2, 3))]
    lead = rng.choice([None, None, 2, 3, -1, -2])
    factors: list[Node] = []
    for text, _ in chosen:
        base: Node = ("par", poly_node(rng, parse_simple(text)))
        roll = rng.random()
        if roll < 0.15:
            base = ("pow", base, rng.randint(1, 3))
        elif roll < 0.22:
            base = ("par", ("prod", [var(0), base]))
        elif roll < 0.27:
            base = ("par", base)
        factors.append(base)
    if lead is not None:
        factors.insert(rng.choice([0, 0, 0, len(factors)]), num(abs(lead)))
    node: Node = prod(factors) if len(factors) > 1 else ("par", factors[0])
    twist = rng.random()
    if twist < 0.07:
        node = ("prod", [("div", node, num(1))])
    elif twist < 0.12 and len(factors) > 1:
        node = ("prod", [("par", ("div", factors[0], num(1))), *factors[1:]])
    elif twist < 0.17 and len(factors) > 1:
        node = ("prod", [("neg", ("par", node))])
    elif twist < 0.22:
        node = ("prod", [num(1), node])
    p = to_poly(node)
    if lead is not None and lead < 0:
        p = {m: -c for m, c in p.items()}
        node = ("neg", ("par", node))
    key = text_of(rng, node)
    given = text_of(rng, poly_node(rng, p))
    others = [
        given,
        text_of(rng, poly_node(rng, near_miss(rng, p))),
        text_of(
            rng,
            ("prod", factors[::-1] if len(factors) > 1 else [num(2), ("par", poly_node(rng, p))]),
        ),
    ]
    if len(factors) > 1:
        merged = ("prod", [("par", poly_node(rng, to_poly(("prod", factors[:2])))), *factors[2:]])
        others.append(text_of(rng, merged))
    return given, key, others


def solution_value(rng: random.Random, c: Fraction, leading: bool = False) -> str:
    if c.denominator == 1:
        text = str(abs(c.numerator)) if leading else str(c.numerator)
        return rng.choice([text, text, f"({text})" if not leading else text])
    if decimal(abs(c)) and rng.random() < 0.4:
        text = literal(rng, abs(c))
    else:
        text = f"{abs(c.numerator)}/{c.denominator}"
    return text if leading else ("-" if c < 0 else "") + text


# One way of answering: variable name (empty for a bare value) to value.
Alternative = dict[str, Fraction]


def solution_text(rng: random.Random, alternatives: list[Alternative]) -> str:
    """Options like `x = 3 or x = -3`, `x = ±3`, `x = 1, y = 2` and bare `3`."""
    if len(alternatives) == 2 and len(alternatives[0]) == 1:
        (k0, a), (k1, b) = next(iter(alternatives[0].items())), next(iter(alternatives[1].items()))
        if k0 == k1 and a == -b and a != 0 and rng.random() < 0.6:
            prefix = f"{k0}{rng.choice([' = ', '=', ' =', '= '])}" if k0 else ""
            return prefix + "±" + solution_value(rng, abs(a), leading=True)
    parts = []
    for alt in alternatives:
        assigns = []
        for name, value in alt.items():
            shown = solution_value(rng, value)
            assigns.append(f"{name}{rng.choice([' = ', '=', ' ='])}{shown}" if name else shown)
        parts.append(rng.choice([", ", " and ", ",", " and "]).join(assigns))
    return rng.choice([" or ", " or ", " or  "]).join(parts)


def solution_item(rng: random.Random) -> tuple[str, str, list[str]]:
    roll = rng.random()
    if roll < 0.45:  # one variable, quadratic with integer roots
        r1, r2 = rng.randint(-6, 6), rng.randint(-6, 6)
        if rng.random() < 0.3:
            r2 = -r1
        s, pr = r1 + r2, r1 * r2
        given = rng.choice(
            [
                f"x^2 - {s}x + {pr} = 0",
                f"x^2 + {pr} = {s}x",
                f"x^2 = {s}x - {pr}",
                f"(x - {r1})(x - {r2}) = 0",
            ]
        )
        given = given.replace("- -", "+ ").replace("+ -", "- ").replace("--", "+")
        if r2 == -r1:
            given = rng.choice([f"x^2 = {r1 * r1}", f"x^2 - {r1 * r1} = 0", f"{r1 * r1} = x^2"])
        sol = sorted({r1, r2})
        right = [{"x": Fraction(r)} for r in sol]
        wrong = [
            [{"x": Fraction(r1)}],
            [{"x": Fraction(r1 + 1)}, {"x": Fraction(r2)}],
            [{"x": Fraction(-r1)}, {"x": Fraction(r2 + 2)}],
        ]
        bare = [{"": Fraction(r)} for r in sol]
        others = [solution_text(rng, w) for w in wrong]
        if rng.random() < 0.3:  # a bare `3 or 5` is also right, which makes a second correct option
            others.append(solution_text(rng, bare))
        if len(sol) == 2 and rng.random() < 0.3:
            others.append(solution_text(rng, [{"x": Fraction(sol[0]), "y": Fraction(1)}]))
        return given, solution_text(rng, right), others
    if roll < 0.7:  # linear
        a, x0, b = rng.choice([1, 2, 3, 4, 5, -2]), rng.randint(-5, 9), rng.randint(-9, 9)
        rhs = a * x0 + b
        given = rng.choice(
            [f"{a}x + {b} = {rhs}", f"{a}x = {rhs - b}", f"x/{abs(a) + 1} = {rng.randint(-4, 4)}"]
        )
        given = given.replace("+ -", "- ")
        if given.startswith("x/"):
            d = int(given.split("/")[1].split()[0])
            x0 = d * int(given.split("= ")[1])
        return (
            given,
            solution_text(rng, [{"x": Fraction(x0)}]),
            [
                solution_text(rng, [{"x": Fraction(x0 + 1)}]),
                solution_text(rng, [{"": Fraction(x0)}]),
                solution_text(rng, [{"x": Fraction(x0)}, {"x": Fraction(x0)}]),
                solution_text(rng, [{"x": Fraction(x0), "y": Fraction(0)}]),
            ],
        )
    if roll < 0.9:  # two variables
        a, b = rng.randint(-5, 5), rng.randint(-5, 5)
        given = rng.choice([f"x + y = {a + b}", f"x - y = {a - b}", f"2x + y = {2 * a + b}"])
        solved = {"x": Fraction(a), "y": Fraction(b)}
        swapped = {"y": Fraction(b), "x": Fraction(a)}
        return (
            given.replace("+ -", "- "),
            solution_text(rng, [solved]),
            [
                solution_text(rng, [swapped]),
                solution_text(rng, [{"x": Fraction(a + 1), "y": Fraction(b)}]),
                solution_text(rng, [{"x": Fraction(a)}]),
                solution_text(rng, [{"": Fraction(a)}]),
            ],
        )
    given = rng.choice(["x = x", "2 = 2", "x^3 = 8", "x^2 = 0", "x + y - y = 4", "0 = 0", "1 = 2"])
    return (
        given,
        solution_text(rng, [{"x": Fraction(2)}]),
        [solution_text(rng, [{"": Fraction(2)}]), solution_text(rng, [{"x": Fraction(0)}]), "0"],
    )


KINDS: dict[str, Callable[[random.Random], tuple[str, str, list[str]]]] = {
    "value": value_item,
    "equivalent": equivalent_item,
    "reduced": reduced_item,
    "factored": factored_item,
    "solution": solution_item,
}

# Characters that decide how a parser treats an edit: operators, digits, spacing that is and is not
# U+0020, a decimal point, and a few non-ASCII characters that look like algebra.
NOISE = (
    list("+-*/^()=., ")
    + list("0123456789xyzoa")
    + [
        "\t",
        "\n",
        "\u00a0",
        "\u2009",
        "\u00d7",
        "\u2212",
        "\u00b2",
        "\u00bd",
        "\u00b1",
        "\uff0b",
        "\u0661",
        " or ",
        " and ",
        "..",
        "^^",
        "--",
        "((",
        "))",
    ]
)


def noisy(rng: random.Random, text: str) -> str:
    for _ in range(rng.randint(1, 3)):
        i = rng.randint(0, len(text))
        roll = rng.random()
        if roll < 0.35:
            text = text[:i] + rng.choice(NOISE) + text[i:]
        elif roll < 0.6 and text:
            text = text[: max(i - 1, 0)] + text[i:]
        elif roll < 0.85 and text:
            text = text[: max(i - 1, 0)] + rng.choice(NOISE) + text[i:]
        elif len(text) > 1:
            j = min(max(i, 1), len(text) - 1)
            text = text[: j - 1] + text[j] + text[j - 1] + text[j + 1 :]
    return text


def limits_item(rng: random.Random) -> tuple[str, Input]:
    """Two spellings of one value, one of which sits at, below or above a limit.

    Below the limit the answer is a match, so a wrong comparison shows; above it, the reason is
    named. The limit is set small so the edge is cheap, or left at the spec's default.
    """
    name = rng.choice(["chars", "depth", "exponent", "bits", "variables", "degree", "terms"])
    delta = rng.choice([-1, 0, 1, 1])
    default = rng.random() < 0.3
    limits: dict[str, Json] = {}
    relation = "equivalent"

    def size(key: str, low: int, high: int, spec_default: int) -> int:
        if default:
            return spec_default
        limits[key] = rng.randint(low, high)
        return int(limits[key])

    if name == "chars":
        n = size("max_input_chars", 0, 40, 256)
        length = max(n + delta, 0)
        ones = max((length + 1) // 2, 1)
        text = "+".join("1" * ones)
        text = text.ljust(length) if length >= len(text) else text[:length].rstrip("+")
        stress, other, relation = text, str(ones), "value"
        if length == 0:
            stress = ""
    elif name == "depth":
        n = size("max_depth", 0, 10, 32)
        d = max(n + delta, 0)
        inner = rng.choice(["x", "x+1", "-x", "2x", "x^2"])
        opener = "-(" if rng.random() < 0.3 else "("
        stress, other = opener * d + inner + ")" * d, inner
    elif name == "exponent":
        n = size("max_exponent", 0, 12, 32)
        e = max(n + delta, 0)
        base = rng.choice(["1", "2", "0"])
        pad = "0" * rng.choice([0, 0, 3])
        stress = f"{base}^{pad}{e}"
        other = {"1": "1", "2": str(2**e), "0": "0" if e else "1"}[base]
        relation = "value"
        if rng.random() < 0.1:
            stress = f"x^{'9' * rng.randint(20, 40)}"
            other = "x"
    elif name == "bits":
        n = size("max_number_bits", 1, 40, 256)
        k = max(n + delta - 1, 0)
        big = str(2**k)
        stress = rng.choice(
            [big, f"1/{big}", f"{big}+{big}", f"{big}+{big}-{big}-{big}", f"{big}*{big}"]
        )
        other = "0" + stress
        relation = rng.choice(["value", "equivalent"])
    elif name == "variables":
        n = size("max_variables", 0, 4, 3)
        letters = "xyzwvu"[: max(n + delta, 0)]
        stress = "+".join(letters) if letters else "1"
        other = "+".join(reversed(letters)) if letters else "0+1"
        if letters and rng.random() < 0.3:
            stress += f"-{letters[0]}"
            other += f"-{letters[0]}"
    elif name == "degree":
        n = size("max_degree", 0, 8, 16)
        g = max(n + delta, 0)
        shape = rng.choice(["single", "split", "power", "cancel"])
        if shape == "single":
            stress, other = f"x^{g}", f"x^{g // 2}x^{g - g // 2}"
        elif shape == "split":
            stress, other = f"x^{g // 2}y^{g - g // 2}", f"y^{g - g // 2}x^{g // 2}"
        elif shape == "power":
            stress, other = f"(x^2)^{max(g // 2, 1)}", f"x^{2 * max(g // 2, 1)}"
        else:
            stress, other = f"x^{g}-x^{g}+1", "1"
    else:
        n = size("max_terms", 0, 10, 128)
        t = max(n + delta - 1, 0)
        shape = rng.choice(["power", "sum", "product", "cancel"])
        if shape == "power":
            stress, other = f"(x+1)^{t}", f"(1+x)^{t}"
        elif shape == "sum":
            stress, other = (
                "+".join(f"x^{i}" for i in range(max(t + 1, 1))),
                "+".join(f"x^{i}" for i in reversed(range(max(t + 1, 1)))),
            )
        elif shape == "product":
            stress, other = "(1+x)(1-x)", "1-x^2"
        else:
            stress, other = "x-x", "0"
    given, option = (stress, other) if rng.random() < 0.5 else (other, stress)
    return name, {
        "relation": relation,
        "given": given,
        "option": option,
        **({"limits": limits} if limits else {}),
    }


DEGENERATE = [
    ("equivalent", "1/(x-x)", "1"),
    ("value", "1/0", "0"),
    ("equivalent", "x/0", "x"),
    ("equivalent", "1/x", "1/x"),
    ("equivalent", "x", "1/2x"),
    ("equivalent", "x", "x/2x"),
    ("value", "1", "1/2/3"),
    ("value", "2", "8/2/2"),
    ("equivalent", "x", "x(x)2"),
    ("value", "1", "2 3"),
    ("equivalent", "x", "x2"),
    ("value", "1", "(1)2"),
    ("value", "512", "2^3^2"),
    ("value", "-1", "-+-+-1"),
    ("equivalent", "x", "+x"),
    ("equivalent", "-x^2", "-(x^2)"),
    ("equivalent", "x", "(x-x)^0x"),
    ("value", "1", "0^0"),
    ("value", "0", "0x"),
    ("equivalent", "x", "x^0x"),
    ("value", "1", "1."),
    ("value", "1", ".5"),
    ("value", "1", "1.2.3"),
    ("value", "1", "2^-1"),
    ("value", "1", "x"),
    ("reduced", "x-x+3/4", "3/4"),
    ("reduced", "0", "0/5"),
    ("reduced", "0", "-0"),
    ("reduced", "4", "4/1"),
    ("factored", "0", "0"),
    ("factored", "x", "x"),
    ("factored", "1", "1"),
    ("factored", "2", "2"),
    ("factored", "x^2", "x*x"),
    ("factored", "2x+2", "x*2+2"),
    ("factored", "x", "x/1"),
    ("solution", "x=x", "x=1"),
    ("solution", "x=1=1", "1"),
    ("solution", "x", "1"),
    ("solution", "x=2", "x=2 or"),
    ("solution", "x=2", "orx=2"),
    ("solution", "x^2=9", "±3"),
    ("solution", "x^2=9", "x=±±3"),
    ("solution", "x=0", "x=±0"),
    ("solution", "o+r=3", "o=1 and r=2"),
    ("solution", "a+n+d=3", "a=1 and n=1 and d=1"),
]

STEM_SPACES = ["\u00a0", "\u2002", "\u2009", "\u202f", "\u3000", "\t", "\n", "\r", "  "]
STEM_NOT_SPACES = [
    "\u0085",
    "\u1680",
    "\u180e",
    "\u2028",
    "\u2029",
    "\u200b",
    "\ufeff",
    "\u000b",
    "\u000c",
    "\u001c",
    "\u2007",
    "\u205f",
    "\u00ad",
]


def stem_for(rng: random.Random, given: str) -> str:
    roll = rng.random()
    if roll < 0.15:
        return rng.choice(["What is the answer?", "Choose one.", given[::-1]])
    text = given
    if " " in text or rng.random() < 0.5:
        pieces = list(text)
        for i, ch in enumerate(pieces):
            if ch == " " and rng.random() < 0.7:
                pieces[i] = rng.choice(STEM_SPACES)
        text = "".join(pieces)
    if rng.random() < 0.15 and text:
        i = rng.randint(0, len(text))
        text = text[:i] + rng.choice(STEM_NOT_SPACES + STEM_SPACES) + text[i:]
    return (
        rng.choice(["Compute ", "What is ", "Simplify: ", ""])
        + text
        + rng.choice(["?", ".", " today"])
    )


def math_check(rng: random.Random) -> Item:
    roll = rng.random()
    if roll < 0.2:
        name, inp = limits_item(rng)
        return (f"limit-{name}", "math_verify", "check", inp)
    if roll < 0.25:
        relation, given, option = rng.choice(DEGENERATE)
        return (
            "degenerate",
            "math_verify",
            "check",
            {"relation": relation, "given": given, "option": option},
        )
    relation = rng.choice(RELATIONS)
    given, key, others = KINDS[relation](rng)
    option = rng.choice([key, key, key, *others])
    family = relation
    if rng.random() < 0.10:
        option = noisy(rng, option)
        family = relation + "-noise"
        if rng.random() < 0.3:
            given = noisy(rng, given)
    return (
        family,
        "math_verify",
        "check",
        {"relation": relation, "given": given, "option": option},
    )


FUZZ = [
    "x",
    "y",
    "2",
    "3",
    "10",
    "0",
    "1",
    ".",
    "5",
    "+",
    "-",
    "*",
    "/",
    "^",
    "(",
    ")",
    " ",
    " ",
    "(x+1)",
    "x^2",
]
FUZZ_SOLUTION = ["=", ",", " or ", " and ", "\u00b1", "x=", "y="]


def math_fuzz(rng: random.Random) -> Item:
    """Token soup for both strings. Most are unreadable, and the ones that are not are odd."""
    relation = rng.choice(RELATIONS)
    pool = FUZZ + (FUZZ_SOLUTION if relation == "solution" else [])

    def soup() -> str:
        return "".join(rng.choice(pool) for _ in range(rng.randint(1, 10)))

    given = rng.choice(["x", "x+1", "2", "1/2", "x^2-1", "x y", "x+y=2", soup()])
    return (
        "fuzz-noise",
        "math_verify",
        "check",
        {"relation": relation, "given": given, "option": soup()},
    )


# Faults found at different steps of the reading order. Parsing (step 4) must decide before
# evaluation (step 5), and `given` must be read in full before the option is looked at.
PARSE_FAULTS = ["", "(", "1x2", "1/2x", "x^2^3", "x^33", "2 3", "x^", "x)"]
EVALUATION_FAULTS = ["x^17", "1/0", "x/(x-x)", "x^9y^9", "x/x^2", "2^255*2^255"]


def math_order(rng: random.Random) -> Item:
    """Two faults in one input, one found by parsing and one by evaluating, in either order."""
    parse, evaluate = rng.choice(PARSE_FAULTS), rng.choice(EVALUATION_FAULTS)
    first, second = (parse, evaluate) if rng.random() < 0.5 else (evaluate, parse)
    roll = rng.random()
    if roll < 0.5:  # an equation whose sides fail differently
        inp = {"relation": "solution", "given": f"{first}={second}", "option": "x=1"}
    elif roll < 0.75:  # the option's values are read in order of appearance
        # An empty value is refused while the option is split, before any value is read.
        second = rng.choice([second, "±", " ± "])
        inp = {"relation": "solution", "given": "x^2=9", "option": f"x={first} or x={second}"}
    else:  # `given` is read in full before the option is looked at
        inp = {"relation": rng.choice(["value", "equivalent"]), "given": first, "option": second}
    return ("order", "math_verify", "check", inp)


def math_claim(rng: random.Random) -> Item:
    relation = rng.choice(RELATIONS)
    given, key, others = KINDS[relation](rng)
    options = [key, *others]
    rng.shuffle(options)
    index = options.index(key)
    family = relation
    if rng.random() < 0.08:
        options[rng.randrange(len(options))] = noisy(rng, rng.choice(options))
        family += "-noise"
    claim: Input = {"relation": relation, "given": given, "options": options, "key": index}
    if rng.random() < 0.7:
        claim["stem"] = stem_for(rng, given)
    if rng.random() < 0.04:
        claim["key"] = rng.choice([-1, len(options), len(options) + 3])
    if rng.random() < 0.05:
        claim["limits"] = {
            rng.choice(["max_terms", "max_degree", "max_number_bits"]): rng.randint(0, 4)
        }
    return (family, "math_verify", "verify_claim", claim)
