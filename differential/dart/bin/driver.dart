/// Runs a differential case file through the Dart implementation.
///
///     dart run bin/driver.dart cases.json results.json
///
/// The result for each case has the shape of the shared vectors' `expected`. A documented caller
/// error becomes `{"caller_error": true}`. Any other exception becomes `{"crash": ...}`, which
/// compare.py always reports. `math_verify` is not implemented in Dart, so those cases get no entry.
library;

import 'dart:convert';
import 'dart:io';

import 'package:ed_eval/ed_eval.dart';

typedef Json = Map<String, Object?>;

RunCounts _counts(Object? raw) {
  final m = raw! as Json;
  return RunCounts(passes: m['passes']! as int, runs: m['runs']! as int);
}

Json _grounding(String op, Json input) {
  final source = input['source']! as String;
  if (op == 'verify') {
    return switch (verify(source, input['quote']! as String)) {
      Found f => {
        'found': true,
        'start': f.start,
        'end': f.end,
        'slice': f.slice,
        'matched_folded': f.matchedFolded,
        'occurrences': f.occurrences,
      },
      NotFound() => {'found': false},
    };
  }
  final targets = [
    for (final t in (input['targets']! as List<Object?>).cast<Json>())
      Target(t['quote']! as String, occurrence: t['occurrence'] as int?),
  ];
  final raw = input['limits'] as Json?;
  const defaults = ResolveLimits();
  final limits = raw == null
      ? defaults
      : ResolveLimits(
          maxWords: raw['max_words'] as int? ?? defaults.maxWords,
          maxTargets: raw['max_targets'] as int? ?? defaults.maxTargets,
        );
  final r = resolve(source, targets, limits: limits);
  return {
    'content_hash': r.contentHash,
    'anchors': [
      for (final a in r.anchors)
        {
          'target': a.target,
          'start': a.start,
          'end': a.end,
          'slice': a.slice,
          'matched_folded': a.matchedFolded,
        },
    ],
    'dropped': [
      for (final d in r.dropped)
        {'target': d.target, 'reason': d.reason.wireName},
    ],
  };
}

Json _stats(String op, Json input) {
  switch (op) {
    case 'wilson':
      return switch (wilson(
        successes: input['successes']! as int,
        trials: input['trials']! as int,
      )) {
        WilsonInterval(:final interval) => {
          'low': interval.low,
          'high': interval.high,
        },
        WilsonInvalid() => {'invalid': true},
      };
    case 'newcombe_difference':
      final d = newcombeDifference(
        baseline: _counts(input['baseline']),
        candidate: _counts(input['candidate']),
      );
      return d == null
          ? {'invalid': true}
          : {'difference': d.difference, 'low': d.low, 'high': d.high};
    case 'compare':
      final verdict = compare(
        baseline: _counts(input['baseline']),
        candidate: _counts(input['candidate']),
        minRuns: input['min_runs'] as int? ?? 5,
      );
      return {'verdict': verdict.wireName};
    default:
      final matrix = [
        for (final row in input['matrix']! as List<Object?>)
          (row! as List<Object?>).cast<int>(),
      ];
      final kappa = cohenKappa(matrix);
      return kappa == null ? {'undefined': true} : {'kappa': kappa};
  }
}

/// The result for one case, or null when Dart does not implement its module.
Json? _run(Json c) {
  final op = c['op']! as String;
  final input = c['input']! as Json;
  try {
    return switch (c['module']) {
      'grounding' => _grounding(op, input),
      'stats' => _stats(op, input),
      _ => null,
    };
  } on ArgumentError {
    // The documented caller error is an unpaired surrogate. The generator cannot write one
    // (Rust's `&str` cannot hold it), so this is here for completeness.
    return {'caller_error': true};
  } on Object catch (e) {
    final text = '${e.runtimeType}: $e';
    return {'crash': text.substring(0, text.length < 200 ? text.length : 200)};
  }
}

void main(List<String> args) {
  final cases = (jsonDecode(File(args[0]).readAsStringSync()) as List<Object?>)
      .cast<Json>();
  final results = <String, Object?>{};
  for (final c in cases) {
    final result = _run(c);
    if (result != null) results[c['id']! as String] = result;
  }
  File(args[1]).writeAsStringSync(jsonEncode(results));
}
