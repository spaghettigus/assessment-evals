/**
 * Small-sample statistics for comparing evaluation pass rates before and after a change.
 * See spec/stats.md.
 */

/** Two-sided 95% standard normal quantile. */
const Z = 1.959963984540054;

/** An interval that ends at zero up to rounding must read the same in every implementation. */
const MARGIN = 1e-12;

export type Interval = { readonly low: number; readonly high: number };

export type WilsonResult = ({ readonly status: "ok" } & Interval) | { readonly status: "invalid" };

export type Proportion = { readonly passes: number; readonly runs: number };

export type DifferenceResult =
  | {
      readonly status: "ok";
      readonly difference: number;
      readonly low: number;
      readonly high: number;
    }
  | { readonly status: "invalid" };

export type Verdict = "better" | "worse" | "no_difference" | "too_few_runs" | "invalid";

export type KappaResult =
  { readonly status: "ok"; readonly kappa: number } | { readonly status: "undefined" };

/** Wilson score interval for `successes` out of `trials` at 95% confidence. */
export function wilson(successes: number, trials: number): WilsonResult {
  if (!Number.isInteger(successes) || !Number.isInteger(trials)) return { status: "invalid" };
  if (trials < 1 || successes < 0 || successes > trials) return { status: "invalid" };

  const n = trials;
  const p = successes / n;
  const z2 = Z * Z;
  const denominator = 1 + z2 / n;
  const centre = (p + z2 / (2 * n)) / denominator;
  const half = (Z * Math.sqrt((p * (1 - p)) / n + z2 / (4 * n * n))) / denominator;

  // Rounding can leave a hair of width at the edges, where the interval is defined to touch 0 or 1.
  const low = successes === 0 ? 0 : Math.max(0, centre - half);
  const high = successes === trials ? 1 : Math.min(1, centre + half);
  return { status: "ok", low, high };
}

/** Newcombe's method 10 interval on `candidate - baseline`. */
export function newcombeDifference(baseline: Proportion, candidate: Proportion): DifferenceResult {
  const first = wilson(baseline.passes, baseline.runs);
  const second = wilson(candidate.passes, candidate.runs);
  if (first.status === "invalid" || second.status === "invalid") return { status: "invalid" };

  const p1 = baseline.passes / baseline.runs;
  const p2 = candidate.passes / candidate.runs;
  const difference = p2 - p1;
  const low = difference - Math.sqrt((p2 - second.low) ** 2 + (first.high - p1) ** 2);
  const high = difference + Math.sqrt((second.high - p2) ** 2 + (p1 - first.low) ** 2);
  return { status: "ok", difference, low, high };
}

/**
 * Verdict on a candidate against a baseline. An interval that includes zero is reported as
 * `too_few_runs` when either side is short, because it then says the test could not detect a
 * change, not that there was none.
 */
export function compare(
  baseline: Proportion,
  candidate: Proportion,
  options: { readonly minRuns?: number } = {},
): Verdict {
  const minRuns = options.minRuns ?? 5;
  const interval = newcombeDifference(baseline, candidate);
  if (interval.status === "invalid") return "invalid";
  if (interval.low > MARGIN) return "better";
  if (interval.high < -MARGIN) return "worse";
  if (baseline.runs < minRuns || candidate.runs < minRuns) return "too_few_runs";
  return "no_difference";
}

/**
 * Cohen's kappa for a square table of counts, rows for the first rater, columns for the second.
 * The counts are summed as integers of any size, so the test for `pe = 1` is exact and
 * `kappa = (D*T - S) / (T*T - S)` loses nothing before its one division.
 */
export function cohenKappa(matrix: readonly (readonly number[])[]): KappaResult {
  const size = matrix.length;
  if (size === 0) return { status: "undefined" };

  const rowTotals = new Array<bigint>(size).fill(0n);
  const columnTotals = new Array<bigint>(size).fill(0n);
  let total = 0n;
  let diagonal = 0n;

  for (const [i, row] of matrix.entries()) {
    if (row.length !== size) return { status: "undefined" };
    for (const [j, value] of row.entries()) {
      if (!Number.isInteger(value) || value < 0) return { status: "undefined" };
      const count = BigInt(value);
      rowTotals[i] = (rowTotals[i] as bigint) + count;
      columnTotals[j] = (columnTotals[j] as bigint) + count;
      total += count;
      if (i === j) diagonal += count;
    }
  }
  if (total === 0n) return { status: "undefined" };

  const chance = rowTotals.reduce((sum, row, i) => sum + row * (columnTotals[i] as bigint), 0n);
  const denominator = total * total - chance;
  if (denominator === 0n) return { status: "undefined" };

  return { status: "ok", kappa: Number(diagonal * total - chance) / Number(denominator) };
}
