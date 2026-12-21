import 'dart:convert';

import 'package:crypto/crypto.dart';

// Source text is handled as a list of code points throughout. Dart strings
// index by UTF-16 code unit, but every offset in the spec is a code point
// index, so searches run on the native string and convert through a table.

final RegExp _wordPattern = RegExp(r'[\p{L}\p{M}\p{N}]', unicode: true);

// A line feed, then deleted characters and whitespace other than a line feed,
// then a line feed.
final RegExp _blankLine = RegExp(
  '\n[\u200B\u200C\u200D\u2060\uFEFF\u00AD\t\r \u00A0\u2002-\u200A\u202F\u3000]*\n',
);

bool _isWord(int cp) => _wordPattern.hasMatch(String.fromCharCode(cp));

bool _isWhitespace(int cp) =>
    cp == 0x09 ||
    cp == 0x0A ||
    cp == 0x0D ||
    cp == 0x20 ||
    cp == 0xA0 ||
    (cp >= 0x2002 && cp <= 0x200A) ||
    cp == 0x202F ||
    cp == 0x3000;

/// Characters that fold to nothing: zero-width characters and the soft hyphen.
bool _isDeleted(int cp) =>
    cp == 0x200B ||
    cp == 0x200C ||
    cp == 0x200D ||
    cp == 0x2060 ||
    cp == 0xFEFF ||
    cp == 0xAD;

/// Start indices of non-overlapping occurrences of [needle] in [haystack],
/// scanning left to right and resuming at the end of each one. Knuth-Morris-
/// Pratt, so the time is linear in both lengths.
Iterable<int> _occurrences(List<int> haystack, List<int> needle) sync* {
  final m = needle.length;
  if (m == 0) return;
  final fail = List<int>.filled(m, 0);
  for (var i = 1, k = 0; i < m; i++) {
    while (k > 0 && needle[i] != needle[k]) {
      k = fail[k - 1];
    }
    if (needle[i] == needle[k]) k++;
    fail[i] = k;
  }
  var k = 0;
  for (var i = 0; i < haystack.length; i++) {
    while (k > 0 && haystack[i] != needle[k]) {
      k = fail[k - 1];
    }
    if (haystack[i] == needle[k]) k++;
    if (k == m) {
      yield i - m + 1;
      k = 0;
    }
  }
}

/// The comparison form of a text. `starts[i]` and `ends[i]` are the original
/// code point range (end exclusive) that produced `runes[i]`.
final class _Folded {
  _Folded(this.runes, this.starts, this.ends);

  final List<int> runes;
  final List<int> starts;
  final List<int> ends;
}

_Folded _fold(List<int> source) {
  final runes = <int>[];
  final starts = <int>[];
  final ends = <int>[];
  void emit(int rune, int start, int end) {
    runes.add(rune);
    starts.add(start);
    ends.add(end);
  }

  var i = 0;
  while (i < source.length) {
    final cp = source[i];
    if (_isDeleted(cp)) {
      i++;
    } else if (_isWhitespace(cp)) {
      // Deleted characters between whitespace do not split the run, but
      // trailing ones are left outside it.
      var lastSpace = i;
      var j = i + 1;
      while (j < source.length &&
          (_isWhitespace(source[j]) || _isDeleted(source[j]))) {
        if (_isWhitespace(source[j])) lastSpace = j;
        j++;
      }
      emit(0x20, i, lastSpace + 1);
      i = lastSpace + 1;
    } else {
      switch (cp) {
        case 0x2018 || 0x2019 || 0x201A || 0x2032:
          emit(0x27, i, i + 1);
        case 0x201C || 0x201D || 0x201E || 0x2033 || 0xAB || 0xBB:
          emit(0x22, i, i + 1);
        case 0x2010 || 0x2011 || 0x2012 || 0x2013 || 0x2014 || 0x2212:
          emit(0x2D, i, i + 1);
        case 0x2026:
          for (var k = 0; k < 3; k++) {
            emit(0x2E, i, i + 1);
          }
        default:
          emit(cp, i, i + 1);
      }
      i++;
    }
  }
  return _Folded(runes, starts, ends);
}

List<int> _trim(List<int> text) {
  var start = 0;
  var end = text.length;
  while (start < end && _isWhitespace(text[start])) {
    start++;
  }
  while (end > start && _isWhitespace(text[end - 1])) {
    end--;
  }
  return text.sublist(start, end);
}

/// Stops `art` matching inside `particle`: a span's first and last remaining
/// code points, with those folding deletes ignored, must not continue into a
/// word character of the nearest remaining neighbour.
bool _atWordEdges(List<int> source, int start, int end) {
  var first = start;
  while (first < end && _isDeleted(source[first])) {
    first++;
  }
  var last = end - 1;
  while (last > first && _isDeleted(source[last])) {
    last--;
  }
  if (_isWord(source[first])) {
    var i = start - 1;
    while (i >= 0 && _isDeleted(source[i])) {
      i--;
    }
    if (i >= 0 && _isWord(source[i])) return false;
  }
  if (_isWord(source[last])) {
    var i = end;
    while (i < source.length && _isDeleted(source[i])) {
      i++;
    }
    if (i < source.length && _isWord(source[i])) return false;
  }
  return true;
}

/// The code points of [text]; an unpaired surrogate is not text.
List<int> _runesOf(String what, String text) {
  final runes = text.runes.toList();
  if (runes.any((cp) => cp >= 0xD800 && cp <= 0xDFFF)) {
    throw ArgumentError.value(what, what, 'contains an unpaired surrogate');
  }
  return runes;
}

/// The source as the matcher needs it. Folding is done once, on first use.
final class _Source {
  _Source(this.string) : runes = _runesOf('source', string);

  final String string;
  final List<int> runes;
  late final _Folded folded = _fold(runes);
}

/// A place in the source where a quote occurs. Offsets are code point indices
/// and [end] is exclusive.
final class Span {
  const Span({
    required this.start,
    required this.end,
    required this.matchedFolded,
  });

  final int start;
  final int end;

  /// True when the quote only matched after folding typography.
  final bool matchedFolded;
}

/// The quote trimmed, and then folded and trimmed again; null when either is
/// empty, because such a quote matches nothing.
({List<int> trimmed, List<int> folded})? _prepare(String quote) {
  final trimmed = _trim(_runesOf('quote', quote));
  final folded = _trim(_fold(trimmed).runes);
  if (trimmed.isEmpty || folded.isEmpty) return null;
  return (trimmed: trimmed, folded: folded);
}

List<Span> _matches(_Source source, String quote) {
  final prepared = _prepare(quote);
  if (prepared == null) return const [];
  final runes = source.runes;

  final trimmed = prepared.trimmed;
  final exact = [
    for (final start in _occurrences(runes, trimmed))
      if (_atWordEdges(runes, start, start + trimmed.length))
        Span(start: start, end: start + trimmed.length, matchedFolded: false),
  ];
  if (exact.isNotEmpty) return exact;

  final folded = source.folded;
  final needle = prepared.folded;
  return [
    for (final at in _occurrences(folded.runes, needle))
      if (_wholeEllipses(folded, at, at + needle.length) &&
          _atWordEdges(
            runes,
            folded.starts[at],
            folded.ends[at + needle.length - 1],
          ))
        Span(
          start: folded.starts[at],
          end: folded.ends[at + needle.length - 1],
          matchedFolded: true,
        ),
  ];
}

/// Folded characters [from, to) neither start nor end inside the three
/// characters one ellipsis folds to.
bool _wholeEllipses(_Folded folded, int from, int to) =>
    (from == 0 || folded.starts[from - 1] != folded.starts[from]) &&
    (to == folded.starts.length || folded.starts[to] != folded.starts[to - 1]);

/// Every place [quote] occurs in [source], accepting differences in
/// typography only. Throws [ArgumentError] when [source] holds an unpaired
/// surrogate.
List<Span> findMatches(String source, String quote) =>
    _matches(_Source(source), quote);

sealed class VerifyResult {
  const VerifyResult();
}

final class Found extends VerifyResult {
  const Found({
    required this.start,
    required this.end,
    required this.slice,
    required this.matchedFolded,
    required this.occurrences,
  });

  /// Describes the first occurrence; [slice] is the original source text.
  final int start;
  final int end;
  final String slice;
  final bool matchedFolded;
  final int occurrences;
}

final class NotFound extends VerifyResult {
  const NotFound();
}

/// Whether [quote] is in [source] at all. Throws [ArgumentError] when
/// [source] holds an unpaired surrogate.
VerifyResult verify(String source, String quote) {
  final text = _Source(source);
  final found = _matches(text, quote);
  if (found.isEmpty) return const NotFound();
  final first = found.first;
  return Found(
    start: first.start,
    end: first.end,
    slice: String.fromCharCodes(text.runes, first.start, first.end),
    matchedFolded: first.matchedFolded,
    occurrences: found.length,
  );
}

/// A quote to anchor. [occurrence] is zero-based and chooses between several
/// matches; without it a quote with several matches is dropped as ambiguous.
final class Target {
  const Target(this.quote, {this.occurrence});

  final String quote;
  final int? occurrence;
}

final class ResolveLimits {
  const ResolveLimits({this.maxWords = 12, this.maxTargets = 8});

  final int maxWords;
  final int maxTargets;
}

final class Anchor {
  const Anchor({
    required this.target,
    required this.start,
    required this.end,
    required this.slice,
    required this.matchedFolded,
  });

  /// Index into the list of targets passed to [resolve].
  final int target;
  final int start;
  final int end;
  final String slice;
  final bool matchedFolded;
}

enum DropReason {
  overTargetLimit('over_target_limit'),
  emptyQuote('empty_quote'),
  notFound('not_found'),
  badOccurrence('bad_occurrence'),
  ambiguous('ambiguous'),
  crossesParagraph('crosses_paragraph'),
  noWords('no_words'),
  tooManyWords('too_many_words'),
  overlapsEarlier('overlaps_earlier');

  const DropReason(this.wireName);

  /// The name used in the spec and the vector files.
  final String wireName;
}

final class Dropped {
  const Dropped({required this.target, required this.reason});

  final int target;
  final DropReason reason;
}

final class Resolution {
  const Resolution({
    required this.contentHash,
    required this.anchors,
    required this.dropped,
  });

  /// Lowercase hex SHA-256 of the UTF-8 source. Anchors are only valid for
  /// the text they were resolved against, so callers keep this with them.
  final String contentHash;
  final List<Anchor> anchors;
  final List<Dropped> dropped;
}

int _wordCount(List<int> span) {
  var count = 0;
  var inWord = false;
  for (final cp in span) {
    final word = _isWord(cp);
    if (word && !inWord) count++;
    inWord = word;
  }
  return count;
}

/// Resolves [targets] to non-overlapping anchors in [source]. Each target is
/// either accepted or dropped for exactly one reason. Throws [ArgumentError]
/// when [source] holds an unpaired surrogate.
Resolution resolve(
  String source,
  List<Target> targets, {
  ResolveLimits limits = const ResolveLimits(),
}) {
  final parsed = _Source(source);
  final runes = parsed.runes;
  for (final target in targets) {
    _runesOf('quote', target.quote);
  }
  final anchors = <Anchor>[];
  final dropped = <Dropped>[];

  DropReason? judge(int index, Target target) {
    if (anchors.length >= limits.maxTargets) return DropReason.overTargetLimit;
    if (_prepare(target.quote) == null) return DropReason.emptyQuote;
    final found = _matches(parsed, target.quote);
    if (found.isEmpty) return DropReason.notFound;
    final wanted = target.occurrence;
    if (wanted != null && (wanted < 0 || wanted >= found.length)) {
      return DropReason.badOccurrence;
    }
    if (wanted == null && found.length > 1) return DropReason.ambiguous;

    final span = found[wanted ?? 0];
    final text = runes.sublist(span.start, span.end);
    if (_blankLine.hasMatch(String.fromCharCodes(text))) {
      return DropReason.crossesParagraph;
    }
    final words = _wordCount(text);
    if (words == 0) return DropReason.noWords;
    if (words > limits.maxWords) return DropReason.tooManyWords;
    if (anchors.any((a) => span.start < a.end && a.start < span.end)) {
      return DropReason.overlapsEarlier;
    }
    anchors.add(
      Anchor(
        target: index,
        start: span.start,
        end: span.end,
        slice: String.fromCharCodes(text),
        matchedFolded: span.matchedFolded,
      ),
    );
    return null;
  }

  for (var i = 0; i < targets.length; i++) {
    final reason = judge(i, targets[i]);
    if (reason != null) dropped.add(Dropped(target: i, reason: reason));
  }

  return Resolution(
    contentHash: sha256.convert(utf8.encode(parsed.string)).toString(),
    anchors: anchors,
    dropped: dropped,
  );
}
