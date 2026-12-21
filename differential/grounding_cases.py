"""Cases for grounding: sources full of typography, and quotes cut from them."""

from __future__ import annotations

import random
import unicodedata

from common import POST15, Input, Item

# ---------------------------------------------------------------------------------------------
# grounding
# ---------------------------------------------------------------------------------------------

WORDS = [
    "cell",
    "membrane",
    "energy",
    "light",
    "water",
    "art",
    "part",
    "particle",
    "sugar",
    "plant",
    "heat",
    "rises",
    "na\u00efve",
    "caf\u00e9",
    "cafe\u0301",
    "Stra\u00dfe",
    "r\u00e9sum\u00e9",
    "\u65e5\u672c\u8a9e",
    "\u0915\u093f\u0924\u093e\u092c",
    "\u092a\u0922\u093c\u094b",
    "x",
    "a",
    "I",
    "2024",
    "3.14",
    "don't",
    "well-known",
    "state-of-the-art",
    "\u00bd",
    "x\u00b2",
    "\u2167",
    "\u00aab",
    "snake_case",
    "\u0301lone",
    "\u03b1\u03b2\u03b3",
    "\u0439\u043e\u0433\u0443\u0440\u0442",
    "a.b",
]
# Stands for a blank line, which `blank_line` spells differently each time.
BLANK = "\0"
JOINS = [
    " ",
    " ",
    " ",
    " ",
    " ",
    " ",
    " ",
    " ",
    " ",
    " ",
    "\u00a0",
    "\n",
    BLANK,
    BLANK,
    "\t",
    " \u2014 ",
    "\u2014",
    " \u2013 ",
    "\u2026 ",
    "... ",
    ". ",
    ", ",
    "\r\n",
    "\u3000",
    "\u2009",
    "\u202f",
    " \u2212 ",
    "; ",
    "  ",
    "\u2003",
]
WRAPS = [
    ("\u201c", "\u201d"),
    ("\u2018", "\u2019"),
    ("(", ")"),
    ('"', '"'),
    ("'", "'"),
    ("\u00ab", "\u00bb"),
    ("\u201e", "\u201c"),
]
DELETED = ["\u200b", "\u200c", "\u200d", "\u2060", "\ufeff", "\u00ad"]
PREFIXES = [
    "\U0001f600",
    "\U0001f469\u200d\U0001f52c",
    "\U0001f1e8\U0001f1e6",
    "e\u0301",
    "\U0001d4b3",
    "\U0001f9ea",
    "\U00020000",
    "\u0301",
    "\U0001f44d\U0001f3fd",
]

FOLD_CLASSES = [
    list("'\u2018\u2019\u201a\u2032"),
    list('"\u201c\u201d\u201e\u2033\u00ab\u00bb'),
    list("-\u2010\u2011\u2012\u2013\u2014\u2212"),
    list(" \u00a0\u2002\u2003\u2004\u2005\u2006\u2007\u2008\u2009\u200a\u202f\u3000\t\n\r"),
]


# What may sit between two line feeds in a blank line, and what may not.
BLANK_FILL = [*DELETED, " ", "\t", "\r", "\u00a0", "\u2003", "\u3000", "\u202f", "\u2009"]
NOT_BLANK_FILL = ["\u000b", "\u0085", "\u2028", "\u180e", "-", "a"]


def blank_line(rng: random.Random) -> str:
    pool = BLANK_FILL if rng.random() < 0.85 else BLANK_FILL + NOT_BLANK_FILL
    return "\n" + "".join(rng.choice(pool) for _ in range(rng.randint(0, 3))) + "\n"


def make_source(rng: random.Random) -> str:
    out = rng.choice(PREFIXES) if rng.random() < 0.3 else ""
    for _ in range(rng.randint(4, 40)):
        word = rng.choice(WORDS)
        if rng.random() < 0.1 and len(word) > 2:
            i = rng.randint(1, len(word) - 1)
            word = word[:i] + rng.choice(DELETED) + word[i:]
        if rng.random() < 0.08:
            left, right = rng.choice(WRAPS)
            word = left + word + right
        join = rng.choice(JOINS)
        out += word + (blank_line(rng) if join == BLANK else join)
        if rng.random() < 0.04:
            out += rng.choice(PREFIXES)
    return out.rstrip() if rng.random() < 0.5 else out


def cut(rng: random.Random, source: str) -> str:
    if not source:
        return ""
    i = rng.randrange(len(source))
    j = min(len(source), i + rng.randint(0, 60))
    if rng.random() < 0.85:  # land on word boundaries, so that most cuts are real quotations
        while i > 0 and source[i - 1].isalnum():
            i -= 1
        while j < len(source) and source[j - 1 : j].isalnum():
            j += 1
    return source[i:j]


def cut_plain(rng: random.Random, source: str) -> str:
    """A slice of the source as plain text, cut anywhere: a model's ASCII rendering of a quote.

    Typography is flattened first, so a slice can start or end inside the three dots an ellipsis
    becomes, which the spec says is not a match.
    """
    flat = []
    for ch in source:
        if ch == "\u2026":
            flat.append("...")
        elif ch in DELETED:
            continue
        else:
            flat.append(next((class_[0] for class_ in FOLD_CLASSES if ch in class_), ch))
    text = "".join(flat)
    i = rng.randrange(len(text) + 1)
    return text[i : i + rng.randint(0, 40)]


def retype(rng: random.Random, quote: str) -> str:
    """Change typography only: every change here is one the spec says folding removes."""
    out: list[str] = []
    for ch in quote:
        for group in FOLD_CLASSES:
            if ch in group and rng.random() < 0.6:
                ch = rng.choice(group)
                break
        out.append(ch)
        if rng.random() < 0.03:
            out.append(rng.choice(DELETED))
    text = "".join(out)
    if rng.random() < 0.3:
        text = (
            text.replace("\u2026", "...") if rng.random() < 0.5 else text.replace("...", "\u2026")
        )
    if rng.random() < 0.2:
        text = " " * rng.randint(0, 2) + text + rng.choice(["", " ", "\n", "\u200b ", " \u200b"])
    return text


def miss(rng: random.Random, quote: str) -> str:
    """A quote that is wrong by one thing the module must not forgive."""
    if not quote:
        return "x"
    i = rng.randrange(len(quote))
    roll = rng.randrange(7)
    if roll == 0:
        return quote[:i] + rng.choice("abxe") + quote[i + 1 :]
    if roll == 1:
        return quote[:i] + quote[i + 1 :]
    if roll == 2:
        return quote.swapcase()
    if roll == 3:
        return unicodedata.normalize(rng.choice(["NFD", "NFC"]), quote)
    if roll == 4:
        return quote[:i] + quote[i] + quote[i:]
    if roll == 5:
        return quote[:i] + " " + quote[i:]
    return quote[: max(i, 1)]


def grounding_verify(rng: random.Random) -> Item:
    source = make_source(rng)
    quote = cut(rng, source)
    roll = rng.random()
    if roll < 0.35:
        family = "exact"
    elif roll < 0.75:
        quote, family = retype(rng, quote), "retyped"
    elif roll < 0.9:
        quote, family = miss(rng, retype(rng, quote)), "miss"
    elif roll < 0.95:
        quote, family = cut(rng, source), "fragment"
    else:
        quote, family = cut_plain(rng, source), "plain-slice"
    return (family, "grounding", "verify", {"source": source, "quote": quote})


def grounding_resolve(rng: random.Random) -> Item:
    source = make_source(rng) * rng.choice([1, 1, 1, 2])
    targets: list[Input] = []
    for _ in range(rng.randint(1, 8)):
        quote = cut(rng, source)
        if rng.random() < 0.5:
            quote = retype(rng, quote)
        if rng.random() < 0.08:
            quote = rng.choice(["...", "\u2014", "\u200b", "  ", "", "\u2026"])
        target: Input = {"quote": quote}
        if rng.random() < 0.3:
            target["occurrence"] = rng.choice([0, 0, 1, 2, -1, 5])
        targets.append(target)
        if rng.random() < 0.2:  # the same quote again, or one nested inside it
            targets.append({"quote": cut(rng, quote) if rng.random() < 0.5 else quote})
    inp: Input = {"source": source, "targets": targets}
    if rng.random() < 0.5:
        limits = {
            "max_words": rng.choice([0, 1, 2, 3, 5, 12, 20]),
            "max_targets": rng.choice([0, 1, 2, 3, 8, 12]),
        }
        inp["limits"] = limits if rng.random() < 0.7 else dict([rng.choice(list(limits.items()))])
    return ("resolve", "grounding", "resolve", inp)


SOUP = [
    "a",
    "b",
    "ab",
    " ",
    " ",
    "\u200b",
    "\u00ad",
    "\u2026",
    ".",
    "\n",
    "\u00a0",
    '"',
    "\u201c",
    "-",
    "\u2014",
    "\u00e9",
    "e\u0301",
    "\U0001f600",
    "\u0301",
    "'",
    "\u2019",
    "\t",
]


def grounding_soup(rng: random.Random) -> Item:
    """Short strings made only of letters, spaces and the characters folding touches.

    Whitespace runs with deleted characters inside them, ellipses that overlap a quote's dots, and
    combining marks next to letters all show up here far more often than in prose.
    """
    source = "".join(rng.choice(SOUP) for _ in range(rng.randint(1, 30)))
    quote = (
        retype(rng, cut(rng, source))
        if rng.random() < 0.5
        else "".join(rng.choice(SOUP) for _ in range(rng.randint(0, 6)))
    )
    if rng.random() < 0.3:
        return (
            "soup-resolve",
            "grounding",
            "resolve",
            {"source": source, "targets": [{"quote": quote}, {"quote": cut(rng, source)}]},
        )
    return ("soup", "grounding", "verify", {"source": source, "quote": quote})


def grounding_ellipsis(rng: random.Random) -> Item:
    """Quotes of dots against ellipses: a match may not start or end inside one ellipsis."""
    tokens = ["a", "b", " ", "\u2026", "\u2026", "...", ".", "a.", ".b", "\u2026\u2026", "\n"]
    source = "".join(rng.choice(tokens) for _ in range(rng.randint(1, 12)))
    flat = source.replace("\u2026", "...")
    i = rng.randrange(len(flat) + 1)
    quote = flat[i : i + rng.randint(1, 8)]
    if rng.random() < 0.3:
        return (
            "ellipsis",
            "grounding",
            "resolve",
            {"source": source, "targets": [{"quote": quote}]},
        )
    return ("ellipsis", "grounding", "verify", {"source": source, "quote": quote})


def grounding_stress(rng: random.Random) -> Item:
    """Long, repetitive sources: where a search that restarts at every position would be slow."""
    n = rng.randint(2000, 6000)
    unit = rng.choice(["a", "ab", "a ", "\u2026", "x\u00ad", "a\u200b"])
    source = unit * n
    quote = unit * (n // 2) + rng.choice(["b", "", "c d"])
    return ("stress", "grounding", "verify", {"source": source, "quote": quote})


def post15_cases() -> list[Item]:
    out: list[Item] = []
    for cp in POST15:
        out.append(("post15", "grounding", "verify", {"source": "a" + chr(cp), "quote": "a"}))
        out.append(("post15", "grounding", "verify", {"source": chr(cp) + "a", "quote": "a"}))
    return out
