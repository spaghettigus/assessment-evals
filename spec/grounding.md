# grounding

Checks that a quotation attributed to a source text is really in that text, and resolves it to an exact span.

A language model asked to quote a passage will often return the right words with the wrong typography: straight
quotes for curly ones, a hyphen for an em dash, one space where the source has a line break. A plain substring
search rejects those, and a fuzzy match accepts quotations the source never contained. This module accepts a
difference in typography and nothing else, and it always returns the span as the source wrote it.

All offsets are code point indices into the original source, with `end` exclusive (see [README.md](README.md)).
The source and every quote are Unicode text. An unpaired surrogate in either is a caller error in every operation.

The search is over untrusted text and must take time linear in the length of the source plus the quote. A search
that restarts the comparison at every position does not.

## Folding

Folding maps a text to a comparison form. It is applied one code point at a time, and every folded character
remembers the original code points it came from.

| Original | Folds to |
|---|---|
| U+200B, U+200C, U+200D, U+2060, U+FEFF, U+00AD (zero-width characters, soft hyphen) | nothing |
| U+2018, U+2019, U+201A, U+2032 | `'` |
| U+201C, U+201D, U+201E, U+2033, U+00AB, U+00BB | `"` |
| U+2010, U+2011, U+2012, U+2013, U+2014, U+2212 | `-` |
| U+2026 (ellipsis) | `...` (three characters that all map back to the one original) |
| A run of one or more whitespace characters | one space, mapping back to the whole run |

Whitespace is U+0009, U+000A, U+000D, U+0020, U+00A0, U+2002 to U+200A, U+202F and U+3000. A deleted character
between two whitespace characters does not split the run and belongs to it. A deleted character before the first
or after the last whitespace character of a run does not belong to it.

Folding does not change case and does not apply Unicode normalisation.

## Matching

`matches(source, quote)` returns the list of spans where the quote occurs.

1. Trim leading and trailing whitespace from the quote. Fold the result and trim it again, because a deleted
   character can hide a leading or trailing space from the first trim. If either result is empty the quote has no
   matches, so a quote made only of zero-width characters matches nothing.
2. **Exact pass.** Find every occurrence of the trimmed, unfolded quote in the source by code point comparison,
   scanning left to right and resuming at the end of each occurrence found, including one that is then discarded.
   Discard occurrences that fail the word-edge rule. If any remain, they are the result, and `matched_folded` is
   `false`.
3. **Folded pass.** Otherwise find the occurrences of the folded and trimmed quote in the folded source the same
   way. Map each back to the original: `start` is the first original code point of the first folded character,
   and `end` is one past the last original code point of the last folded character. Discard an occurrence that
   starts or ends part-way through the three characters of one ellipsis, and occurrences that fail the word-edge
   rule. `matched_folded` is `true`.

**Word-edge rule.** A word character is a code point whose Unicode general category starts with `L`, `M` or `N`.
Combining marks are included so that `cafe` is not found inside `café` written with a combining accent. The rule
ignores every code point that folding deletes, inside the span and outside it. If the span's first remaining code
point is a word character, the nearest remaining source code point before the span must not be one. If the span's
last remaining code point is a word character, the nearest remaining source code point after the span must not be
one. The rule is checked on the original source, and it is what stops `art` from matching inside `particle`, or
inside `part` written with a soft hyphen, whether or not the quote carries the soft hyphen too.

General categories are those of the Unicode version the language runtime ships. A character added to Unicode
recently can therefore be classed differently by two implementations, and the vectors use none added after
Unicode 15.

## Operations

### `verify`

Whether the quote is in the source at all. Any one occurrence proves it.

Input: `{ "source": string, "quote": string }`.

Expected when found:
`{ "found": true, "start": int, "end": int, "slice": string, "matched_folded": bool, "occurrences": int }`, where
`start`, `end` and `slice` describe the first occurrence and `slice` is the original source text of that span.

Expected otherwise: `{ "found": false }`.

### `resolve`

Resolves a list of quotes to non-overlapping anchors in one source. Each target is either accepted as an anchor or
dropped with one reason, so the caller can report exactly what it kept.

Input:

```json
{
  "source": "…",
  "targets": [ { "quote": "…", "occurrence": 0 } ],
  "limits": { "max_words": 12, "max_targets": 8 }
}
```

`occurrence` is optional and zero-based. `limits` is optional, and the values shown are the defaults.

Targets are processed in order. For each, the first rule that applies decides:

| Order | Condition | Reason |
|---|---|---|
| 1 | `max_targets` anchors are already accepted | `over_target_limit` |
| 2 | The quote is empty after trimming, or after folding and trimming again | `empty_quote` |
| 3 | There are no matches | `not_found` |
| 4 | `occurrence` is given and is not a valid index into the matches | `bad_occurrence` |
| 5 | `occurrence` is absent and there is more than one match | `ambiguous` |
| 6 | The span's original text contains a blank line | `crosses_paragraph` |
| 7 | The span contains no word | `no_words` |
| 8 | The span contains more than `max_words` words | `too_many_words` |
| 9 | The span overlaps an anchor accepted earlier | `overlaps_earlier` |

A blank line is a line feed, then any number of deleted characters and whitespace characters other than a line
feed, then a line feed. A word is a maximal run of word characters. Two spans overlap when each starts before the other ends.

Expected:

```json
{
  "content_hash": "…",
  "anchors": [ { "target": 0, "start": 0, "end": 0, "slice": "…", "matched_folded": false } ],
  "dropped": [ { "target": 1, "reason": "ambiguous" } ]
}
```

`target` is the index into the input list. `content_hash` is the lowercase hexadecimal SHA-256 of the source
encoded as UTF-8. An anchor is only meaningful for the exact text it was resolved against, so a caller stores the
hash with its anchors and discards them when the source's hash changes.

## Out of scope

Case-insensitive matching, Unicode normalisation (a precomposed and a decomposed `é` do not match), stemming,
paraphrase detection, and matching across markup. A quotation that differs from the source by a single letter is
reported as not found, which is the intended behaviour.
