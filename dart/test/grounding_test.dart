import 'package:ed_eval/ed_eval.dart';
import 'package:test/test.dart';

void main() {
  test('a folded anchor slices the original typography', () {
    const source = 'He said \u201Cthe cell\u201D\u2014then left.';
    final r = resolve(source, [const Target('"the cell"-then')]);
    expect(r.anchors.single.slice, '\u201Cthe cell\u201D\u2014then');
    expect(r.anchors.single.matchedFolded, isTrue);
  });

  test('a quote of zero-width characters inside a word matches nothing', () {
    expect(findMatches('a\u200Bb', '\u200B'), isEmpty);
  });

  test('a leading soft hyphen does not let a span start inside a word', () {
    expect(findMatches('Take p\u00ADart of it.', '\u00ADart'), isEmpty);
  });

  test('an unpaired surrogate in a quote is a caller error', () {
    expect(() => verify('abc', 'a\uD800'), throwsArgumentError);
    expect(
      () => resolve('abc', [const Target('b'), const Target('\uDC00')]),
      throwsArgumentError,
    );
  });

  test('a source with an unpaired surrogate is a caller error', () {
    expect(() => verify('a\uD800b', 'a'), throwsArgumentError);
    expect(() => resolve('a\uDC00b', const []), throwsArgumentError);
  });

  test(
    'a quote that nearly fits a long source is not found, and is found where it fits',
    () {
      final source = 'a' * 100000;
      final quote = '${'a' * 50000}b';
      expect(verify(source, quote), isA<NotFound>());
      final hit = verify('$source $quote', quote) as Found;
      expect((hit.start, hit.end, hit.occurrences), (100001, 150002, 1));
    },
  );
}
