import 'dart:math' as math;

/// The 97.5th percentile of the standard normal distribution (95%, two-sided).
const double _z = 1.959963984540054;

/// An interval that ends at zero up to rounding is not read as excluding it.
const double _margin = 1e-12;

/// A confidence interval for a proportion, both ends inside [0, 1].
final class Interval {
  const Interval(this.low, this.high);

  final double low;
  final double high;
}

/// Pass counts for one side of a comparison.
final class RunCounts {
  const RunCounts({required this.passes, required this.runs});

  final int passes;
  final int runs;

  bool get isValid => runs >= 1 && passes >= 0 && passes <= runs;
}

/// The Wilson score interval, or [WilsonInvalid] when the counts are not a
/// possible binomial outcome.
sealed class WilsonResult {
  const WilsonResult();
}

final class WilsonInterval extends WilsonResult {
  const WilsonInterval(this.interval);

  final Interval interval;
}

final class WilsonInvalid extends WilsonResult {
  const WilsonInvalid();
}

WilsonResult wilson({required int successes, required int trials}) {
  if (trials < 1 || successes < 0 || successes > trials) {
    return const WilsonInvalid();
  }
  final n = trials.toDouble();
  final p = successes / n;
  final z2 = _z * _z;
  final denominator = 1 + z2 / n;
  final center = (p + z2 / (2 * n)) / denominator;
  final half = _z * math.sqrt(p * (1 - p) / n + z2 / (4 * n * n)) / denominator;
  // The ends are pinned because rounding can leave 1e-17 where the interval
  // is exactly 0 or 1.
  final low = successes == 0 ? 0.0 : math.max(0.0, center - half);
  final high = successes == trials ? 1.0 : math.min(1.0, center + half);
  return WilsonInterval(Interval(low, high));
}

/// The difference between two proportions with its interval.
final class DifferenceInterval {
  const DifferenceInterval({
    required this.difference,
    required this.low,
    required this.high,
  });

  final double difference;
  final double low;
  final double high;
}

/// Newcombe's method 10 for `candidate - baseline`, or null when either side
/// is invalid.
DifferenceInterval? newcombeDifference({
  required RunCounts baseline,
  required RunCounts candidate,
}) {
  final w1 = _intervalOf(baseline);
  final w2 = _intervalOf(candidate);
  if (w1 == null || w2 == null) return null;
  final p1 = baseline.passes / baseline.runs;
  final p2 = candidate.passes / candidate.runs;
  final d = p2 - p1;
  return DifferenceInterval(
    difference: d,
    low: d - math.sqrt(math.pow(p2 - w2.low, 2) + math.pow(w1.high - p1, 2)),
    high: d + math.sqrt(math.pow(w2.high - p2, 2) + math.pow(p1 - w1.low, 2)),
  );
}

Interval? _intervalOf(RunCounts counts) =>
    switch (wilson(successes: counts.passes, trials: counts.runs)) {
      WilsonInterval(:final interval) => interval,
      WilsonInvalid() => null,
    };

enum Verdict {
  better,
  worse,
  tooFewRuns,
  noDifference,
  invalid;

  /// The name used in the spec and the vector files.
  String get wireName => switch (this) {
    better => 'better',
    worse => 'worse',
    tooFewRuns => 'too_few_runs',
    noDifference => 'no_difference',
    invalid => 'invalid',
  };
}

/// Judges a candidate against a baseline. An interval that spans zero is only
/// called `noDifference` when both sides have at least [minRuns] runs;
/// otherwise the test could not have detected a change and the verdict says so.
Verdict compare({
  required RunCounts baseline,
  required RunCounts candidate,
  int minRuns = 5,
}) {
  final diff = newcombeDifference(baseline: baseline, candidate: candidate);
  if (diff == null) return Verdict.invalid;
  if (diff.low > _margin) return Verdict.better;
  if (diff.high < -_margin) return Verdict.worse;
  if (baseline.runs < minRuns || candidate.runs < minRuns) {
    return Verdict.tooFewRuns;
  }
  return Verdict.noDifference;
}

/// Cohen's kappa for a square agreement table, or null where it is undefined:
/// empty or non-square table, a negative count, no items, or both raters
/// using a single category.
double? cohenKappa(List<List<int>> matrix) {
  final k = matrix.length;
  if (k == 0 || matrix.any((row) => row.length != k)) return null;
  if (matrix.any((row) => row.any((c) => c < 0))) return null;

  // Exact at any size: counts and their products pass 64 bits.
  final rowTotals = List<BigInt>.filled(k, BigInt.zero);
  final colTotals = List<BigInt>.filled(k, BigInt.zero);
  var n = BigInt.zero;
  var diagonal = BigInt.zero;
  for (var i = 0; i < k; i++) {
    for (var j = 0; j < k; j++) {
      final c = BigInt.from(matrix[i][j]);
      rowTotals[i] += c;
      colTotals[j] += c;
      n += c;
      if (i == j) diagonal += c;
    }
  }
  if (n == BigInt.zero) return null;

  var chance = BigInt.zero;
  for (var i = 0; i < k; i++) {
    chance += rowTotals[i] * colTotals[i];
  }
  final nn = n * n;
  if (chance == nn) return null;

  // (po - pe) / (1 - pe), multiplied through by n².
  return (diagonal * n - chance).toDouble() / (nn - chance).toDouble();
}
