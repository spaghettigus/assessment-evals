//! A substring taken at word boundaries of a generated source is always found, exactly.
#![allow(clippy::unwrap_used, clippy::indexing_slicing)]

use grounding::{Source, verify};
use proptest::prelude::*;

/// A source built from words and separators, with the code point range of each word.
fn source() -> impl Strategy<Value = (String, Vec<(usize, usize)>)> {
    let word = "[a-zA-Z0-9éß]{1,6}";
    let separator = prop::sample::select(vec![" ", ", ", "\n", " (", ") ", ". "]);
    prop::collection::vec((word, separator), 1..12).prop_map(|parts| {
        let mut text = String::new();
        let mut ranges = Vec::new();
        let mut length = 0;
        for (word, separator) in parts {
            let start = length;
            length += word.chars().count();
            ranges.push((start, length));
            text.push_str(&word);
            length += separator.chars().count();
            text.push_str(separator);
        }
        (text, ranges)
    })
}

proptest! {
    #[test]
    fn a_word_aligned_substring_is_found_exactly(
        (text, ranges) in source(),
        a in any::<prop::sample::Index>(),
        b in any::<prop::sample::Index>(),
    ) {
        let (i, j) = (a.index(ranges.len()), b.index(ranges.len()));
        let (first, last) = (i.min(j), i.max(j));
        let start = ranges[first].0;
        let end = ranges[last].1;
        let quote: String = text.chars().skip(start).take(end - start).collect();

        let source = Source::new(&text);
        let found = verify(&source, &quote);
        prop_assert!(found.is_some(), "quote {quote:?} not found in {text:?}");
        let found = found.unwrap();
        prop_assert!(!found.span.matched_folded);
        prop_assert_eq!(found.slice, quote.as_str());
        prop_assert!(found.span.start <= start);
        prop_assert!(found.occurrences >= 1);
    }
}
