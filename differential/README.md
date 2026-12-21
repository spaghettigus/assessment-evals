# Differential test

The shared vectors check the cases someone thought of. This test looks for the ones nobody did. It
generates inputs, runs each through every implementation of the module, and fails if any two answers
differ. Nothing here says what the right answer is; the specs in `spec/` do that.

| Module | Compared across |
|---|---|
| `math_verify` | Rust, Python, TypeScript |
| `grounding` | Rust, Python, TypeScript, Dart |
| `stats` | Python, TypeScript, Dart |

## Run it

```
just differential                  # seed 20260101, 10000 cases, a few seconds once built
just differential 7 50000          # another seed and size
just differential-check            # format, lint and type checks for the files in this directory
```

The seed is the first line printed. `generate.py` writes `out/cases.json` (the same seed and count give
the same bytes), one driver per language writes `out/<language>.json`, and `compare.py` reads them.
The summary shows what the cases reached: how many were verified, rejected, skipped (by reason), found,
not found, and so on. A run that only saw "unreadable" would show it there.

## What the cases are

Related pairs, so that the inputs reach past the first parse error: an expression beside a reordered,
expanded, factored, decimal or fraction form, and a near miss of each; quotations cut from a source
and retyped (curly quotes, dashes, ellipses, odd spaces, soft hyphens, emoji and combining marks
before the span). Also values at, below and above every limit, string soup built from the characters
folding touches, pairs found by search whose stats interval ends near zero, and mutations of
the shared vectors' own inputs.

## When it fails

1. Repeat the run with the printed seed and count. To see more than 12 disagreements, run
   `python3 differential/compare.py differential/out/cases.json differential/out --show 100`.
2. Read the spec for that input and decide which language is wrong. Fix that implementation.
3. Add the smallest input as a case in `spec/test-vectors/<module>.json` with an `expected` taken from
   the spec, not from any implementation, and run `just vectors`. The vector is what keeps it fixed.

A crash fails the run even if every language crashes. A missing result for a case a language should
cover also fails it. A documented caller error (a limit out of range, a key outside the options) is
one common value, `caller_error`.

## What is permitted

Two differences, both counted in the output. A letter added after Unicode 15 may be a word character
in one language and not in another, so `post15` cases (a fixed list) may differ. And when a string has
two faults in the same reading step, the spec lets an implementation report either, so for the
`noise`, `fuzz-noise` and `mutant` cases a difference in the reason, with the same status, is allowed.

## What agreement does not prove

All four may share one misreading of the spec. The generator only reaches what it was written to
reach. Unpaired surrogates are not generated, because Rust's `&str` cannot hold one. Rust's limit types
are unsigned, so its driver reports a negative or fractional limit as a caller error itself. Stats has
no Rust implementation and `math_verify` has no Dart one, so those comparisons have fewer voices.
