//! A source text indexed by code point, and the matching of quotations against it.

use std::cell::OnceCell;

use crate::text::{Folded, fold, is_deleted, is_space, is_word};

/// A half-open range of code point indices into the source.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Span {
    pub start: usize,
    pub end: usize,
    /// True when the quote matched only after folding typography.
    pub matched_folded: bool,
}

/// A source text. Offsets are code point indices, converted to byte offsets only to slice.
pub struct Source<'a> {
    text: &'a str,
    chars: Vec<char>,
    /// `byte_offsets[i]` is the byte offset of code point `i`; the last entry is `text.len()`.
    byte_offsets: Vec<usize>,
    folded: OnceCell<Folded>,
}

impl<'a> Source<'a> {
    pub fn new(text: &'a str) -> Self {
        let mut byte_offsets: Vec<usize> = text.char_indices().map(|(offset, _)| offset).collect();
        byte_offsets.push(text.len());
        Self {
            text,
            chars: text.chars().collect(),
            byte_offsets,
            folded: OnceCell::new(),
        }
    }

    pub fn text(&self) -> &'a str {
        self.text
    }

    pub(crate) fn chars(&self) -> &[char] {
        &self.chars
    }

    /// The original text of a span. An out-of-range span gives the empty string.
    pub fn slice(&self, span: Span) -> &'a str {
        match (
            self.byte_offsets.get(span.start),
            self.byte_offsets.get(span.end),
        ) {
            (Some(&from), Some(&to)) if from <= to => self.text.get(from..to).unwrap_or(""),
            _ => "",
        }
    }

    /// Every place `quote` occurs, left to right, without overlap between occurrences of one pass.
    /// An exact match, if there is one, hides the folded matches.
    pub fn matches(&self, quote: &str) -> Vec<Span> {
        Quote::new(quote).map_or_else(Vec::new, |quote| self.find(&quote))
    }

    pub(crate) fn find(&self, quote: &Quote) -> Vec<Span> {
        let exact: Vec<Span> = occurrences(&self.chars, &quote.exact)
            .into_iter()
            .map(|(start, end)| Span {
                start,
                end,
                matched_folded: false,
            })
            .filter(|span| self.has_word_edges(*span))
            .collect();
        if !exact.is_empty() {
            return exact;
        }

        let source = self.folded.get_or_init(|| fold(&self.chars));
        occurrences(&source.chars, &quote.folded)
            .into_iter()
            .filter(|&(first, last)| !source.splits_origin(first) && !source.splits_origin(last))
            .filter_map(|(first, last)| {
                let start = source.origins.get(first)?.0;
                let end = source.origins.get(last.checked_sub(1)?)?.1;
                Some(Span {
                    start,
                    end,
                    matched_folded: true,
                })
            })
            .filter(|span| self.has_word_edges(*span))
            .collect()
    }

    /// A span that starts or ends inside a word is not a match: `art` is not in `particle`. Code
    /// points that folding deletes are ignored on both sides of the edge, so a soft hyphen can
    /// neither hide a word nor stand in for one.
    fn has_word_edges(&self, span: Span) -> bool {
        let kept = |c: &&char| !is_deleted(**c);
        let inside = self.chars.get(span.start..span.end).unwrap_or_default();
        let first = inside.iter().find(kept).copied();
        let last = inside.iter().rev().find(kept).copied();
        let before = self
            .chars
            .get(..span.start)
            .and_then(|head| head.iter().rev().find(kept))
            .copied();
        let after = self
            .chars
            .get(span.end..)
            .and_then(|tail| tail.iter().find(kept))
            .copied();
        let starts_in_word = first.is_some_and(is_word) && before.is_some_and(is_word);
        let ends_in_word = last.is_some_and(is_word) && after.is_some_and(is_word);
        !starts_in_word && !ends_in_word
    }
}

/// A quotation ready to search for: trimmed for the exact pass, and folded then trimmed again for
/// the folded pass.
pub(crate) struct Quote {
    exact: Vec<char>,
    folded: Vec<char>,
}

impl Quote {
    /// `None` when nothing is left after either trim, because such a quote matches nothing. The
    /// second trim matters because a deleted character can hide a space from the first.
    pub(crate) fn new(quote: &str) -> Option<Self> {
        let exact: Vec<char> = quote.trim_matches(is_space).chars().collect();
        let folded = fold(&exact).chars;
        let folded = trim_spaces(&folded).to_vec();
        (!folded.is_empty()).then_some(Self { exact, folded })
    }
}

/// Folding turns every whitespace run into the single character U+0020.
fn trim_spaces(text: &[char]) -> &[char] {
    let start = text.iter().take_while(|c| **c == ' ').count();
    let end = text.len() - text.iter().rev().take_while(|c| **c == ' ').count();
    text.get(start..end.max(start)).unwrap_or(&[])
}

/// Non-overlapping occurrences of `needle` in `haystack`, scanning left to right and resuming at
/// the end of each one found. Knuth-Morris-Pratt, so the time is linear in both lengths.
fn occurrences(haystack: &[char], needle: &[char]) -> Vec<(usize, usize)> {
    let mut found = Vec::new();
    if needle.is_empty() {
        return found;
    }
    // `fallback[i]` is the length of the longest proper prefix of `needle[..=i]` that is also a suffix.
    let mut fallback = vec![0usize; needle.len()];
    let mut matched = 0;
    for i in 1..needle.len() {
        while matched > 0 && needle.get(i) != needle.get(matched) {
            matched = fallback.get(matched - 1).copied().unwrap_or(0);
        }
        if needle.get(i) == needle.get(matched) {
            matched += 1;
        }
        if let Some(slot) = fallback.get_mut(i) {
            *slot = matched;
        }
    }
    matched = 0;
    for (i, c) in haystack.iter().enumerate() {
        while matched > 0 && needle.get(matched) != Some(c) {
            matched = fallback.get(matched - 1).copied().unwrap_or(0);
        }
        if needle.get(matched) == Some(c) {
            matched += 1;
        }
        if matched == needle.len() {
            found.push((i + 1 - matched, i + 1));
            matched = 0;
        }
    }
    found
}
