import 'package:ed_eval/ed_eval.dart';
import 'package:test/test.dart';

void main() {
  test(
    'the Wilson interval is inside [0, 1] and contains the observed rate',
    () {
      for (var n = 1; n <= 30; n++) {
        for (var s = 0; s <= n; s++) {
          final result = wilson(successes: s, trials: n);
          final i = (result as WilsonInterval).interval;
          final p = s / n;
          expect(i.low, inInclusiveRange(0, 1), reason: '$s/$n');
          expect(i.high, inInclusiveRange(0, 1), reason: '$s/$n');
          expect(i.low, lessThanOrEqualTo(p + 1e-12), reason: '$s/$n');
          expect(i.high, greaterThanOrEqualTo(p - 1e-12), reason: '$s/$n');
          expect(i.low, lessThan(i.high), reason: '$s/$n');
        }
      }
    },
  );
}
