import 'dart:convert';
import 'dart:io';

import 'package:ed_eval/ed_eval.dart';
import 'package:test/test.dart';

typedef Json = Map<String, Object?>;

const _tolerance = 1e-9;

List<Json> _loadCases(String name) {
  final file = File('../spec/test-vectors/$name.json');
  final doc = jsonDecode(file.readAsStringSync()) as Json;
  return (doc['cases']! as List<Object?>).cast<Json>();
}

RunCounts _counts(Object? raw) {
  final m = raw! as Json;
  return RunCounts(passes: m['passes']! as int, runs: m['runs']! as int);
}

Json _groundingOp(String op, Json input) {
  switch (op) {
    case 'verify':
      return switch (verify(
        input['source']! as String,
        input['quote']! as String,
      )) {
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
    case 'resolve':
      final targets = [
        for (final t in (input['targets']! as List<Object?>).cast<Json>())
          Target(t['quote']! as String, occurrence: t['occurrence'] as int?),
      ];
      final rawLimits = input['limits'] as Json?;
      final limits = rawLimits == null
          ? const ResolveLimits()
          : ResolveLimits(
              maxWords: rawLimits['max_words'] as int? ?? 12,
              maxTargets: rawLimits['max_targets'] as int? ?? 8,
            );
      final r = resolve(input['source']! as String, targets, limits: limits);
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
  throw StateError('unknown op: $op');
}

Json _statsOp(String op, Json input) {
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
      final v = compare(
        baseline: _counts(input['baseline']),
        candidate: _counts(input['candidate']),
        minRuns: input['min_runs'] as int? ?? 5,
      );
      return {'verdict': v.wireName};
    case 'cohen_kappa':
      final matrix = [
        for (final row in (input['matrix']! as List<Object?>))
          (row! as List<Object?>).cast<int>(),
      ];
      final k = cohenKappa(matrix);
      return k == null ? {'undefined': true} : {'kappa': k};
  }
  throw StateError('unknown op: $op');
}

/// Describes the first difference between [expected] and [actual], or null.
/// Floats compare within the tolerance; everything else compares exactly, and
/// an object with extra or missing fields differs.
String? _diff(Object? expected, Object? actual, String path) {
  if (expected is Map<String, Object?> && actual is Map<String, Object?>) {
    for (final key in {...expected.keys, ...actual.keys}) {
      if (!expected.containsKey(key)) return '$path.$key: unexpected field';
      if (!actual.containsKey(key)) return '$path.$key: missing field';
      final d = _diff(expected[key], actual[key], '$path.$key');
      if (d != null) return d;
    }
    return null;
  }
  if (expected is List<Object?> && actual is List<Object?>) {
    if (expected.length != actual.length) {
      return '$path: length ${actual.length}, expected ${expected.length}';
    }
    for (var i = 0; i < expected.length; i++) {
      final d = _diff(expected[i], actual[i], '$path[$i]');
      if (d != null) return d;
    }
    return null;
  }
  if (expected is num &&
      actual is num &&
      (expected is double || actual is double)) {
    return (expected - actual).abs() <= _tolerance
        ? null
        : '$path: $actual, expected $expected';
  }
  return expected == actual ? null : '$path: $actual, expected $expected';
}

void _runFile(String name, Json Function(String, Json) run) {
  group('vectors: $name', () {
    final cases = _loadCases(name);
    final ids = cases.map((c) => c['id']! as String).toList();
    test('ids are unique', () => expect(ids.toSet().length, ids.length));
    for (final c in cases) {
      test(c['id']! as String, () {
        final actual = run(c['op']! as String, c['input']! as Json);
        expect(_diff(c['expected'], actual, 'expected'), isNull);
      });
    }
  });
}

void main() {
  _runFile('grounding', _groundingOp);
  _runFile('stats', _statsOp);
}
