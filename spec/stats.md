# stats

Small-sample statistics for deciding whether a change to an AI pipeline made its evaluation results better, worse,
or not measurably different.

An evaluation scenario is run a few times before and after a change, and each run passes or fails. The run counts
are small (three to twenty), and pass rates of `0/n` and `n/n` are common. The functions below are chosen for that
setting.

## Operations

### `wilson`

The Wilson score interval for a binomial proportion (Wilson, 1927). It is used in place of the normal-approximation
interval because that one collapses to zero width at `0/n` and `n/n` and can leave `[0, 1]` for small `n`.

Input: `{ "successes": int, "trials": int }`. The quantile is fixed at `z = 1.959963984540054` (95%, two-sided).

With `n = trials`, `p = successes / n`:

```
denominator = 1 + z²/n
centre      = (p + z²/(2n)) / denominator
half        = z * sqrt(p(1−p)/n + z²/(4n²)) / denominator
low         = max(0, centre − half)
high        = min(1, centre + half)
```

When `successes = 0`, `low` is exactly `0`. When `successes = trials`, `high` is exactly `1`.

Expected: `{ "low": float, "high": float }`, or `{ "invalid": true }` when `trials < 1`, `successes < 0` or
`successes > trials`.

### `newcombe_difference`

The interval on the difference between two independent proportions, built from each side's Wilson interval
(Newcombe, 1998, method 10). The difference is `candidate − baseline`.

Input: `{ "baseline": { "passes": int, "runs": int }, "candidate": { "passes": int, "runs": int } }`.

With `p1`, `[l1, u1]` for the baseline and `p2`, `[l2, u2]` for the candidate:

```
d    = p2 − p1
low  = d − sqrt((p2 − l2)² + (u1 − p1)²)
high = d + sqrt((u2 − p2)² + (p1 − l1)²)
```

Expected: `{ "difference": float, "low": float, "high": float }`, or `{ "invalid": true }` when either side is
invalid for `wilson`.

### `compare`

The verdict on a candidate against a baseline.

Input: as `newcombe_difference`, plus an optional `"min_runs": int` (default `5`).

1. If either side is invalid, the verdict is `invalid`.
2. If `low > 1e-12`, the verdict is `better`.
3. If `high < -1e-12`, the verdict is `worse`.
4. Otherwise, if either side has fewer than `min_runs` runs, the verdict is `too_few_runs`.
5. Otherwise the verdict is `no_difference`.

The small margin in steps 2 and 3 keeps an interval that ends at zero up to rounding from being read differently by
two implementations. Step 4 exists because an interval that includes zero means two different things. With enough runs it is evidence
that the change made little difference. With three runs a side it is only a statement that the test could not have
detected one, and the report should say that instead of implying the change is safe.

Expected: `{ "verdict": string }`.

### `cohen_kappa`

Agreement between two raters beyond what chance would produce (Cohen, 1960). It is used to compare an automated
judge's labels with a person's labels on the same items.

Input: `{ "matrix": [[int]] }`, a square table in which `matrix[i][j]` counts the items the first rater put in
category `i` and the second in category `j`.

```
n  = sum of all cells
po = (sum of the diagonal) / n
pe = sum over i of (row_total[i] * column_total[i]) / n²
kappa = (po − pe) / (1 − pe)
```

Expected: `{ "kappa": float }`, or `{ "undefined": true }` when the matrix is empty, is not square, contains a
negative count, sums to zero, or has `pe = 1` (both raters used a single category).

Kappa is computed in exact integer arithmetic up to one final division. With `d` the sum of the diagonal and `s`
the sum over `i` of `row_total[i] * column_total[i]`, it is `(d·n − s) / (n² − s)`, and `pe = 1` is the case
`s = n²`. Subtracting two rounded rates loses digits when agreement is nearly perfect, and the products pass 64
bits for a table of a few thousand million items.

## Out of scope

Continuity corrections, exact (Clopper-Pearson) intervals, pooling across scenarios, weighted kappa, and more than
two raters. Runs are assumed independent, which does not hold when the runs of one scenario share a provider outage.

## References

Cohen, J. (1960). A coefficient of agreement for nominal scales. *Educational and Psychological Measurement,
20*(1), 37–46.

Newcombe, R. G. (1998). Interval estimation for the difference between independent proportions: Comparison of
eleven methods. *Statistics in Medicine, 17*(8), 873–890.

Wilson, E. B. (1927). Probable inference, the law of succession, and statistical inference. *Journal of the
American Statistical Association, 22*(158), 209–212.
