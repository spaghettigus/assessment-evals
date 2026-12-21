//! Turning a list of quotations into non-overlapping anchors, or a reason for each one dropped.

use std::fmt;

use sha2::{Digest, Sha256};

use crate::source::{Quote, Source, Span};
use crate::text::{is_deleted, is_space, is_word};

/// A quotation to find, and which of several matches is meant.
#[derive(Debug, Clone, Copy)]
pub struct Target<'a> {
    pub quote: &'a str,
    /// Zero-based index into the matches. A negative or too-large index is dropped as
    /// [`DropReason::BadOccurrence`]. Without one, a quote must match exactly once.
    pub occurrence: Option<i64>,
}

/// Limits for [`resolve`]; the fields are the spec's defaults.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Limits {
    pub max_words: usize,
    pub max_targets: usize,
}

impl Default for Limits {
    fn default() -> Self {
        Self {
            max_words: 12,
            max_targets: 8,
        }
    }
}

/// An accepted target and the source text it resolved to.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Anchor<'a> {
    /// Index into the input targets.
    pub target: usize,
    pub span: Span,
    pub slice: &'a str,
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum DropReason {
    OverTargetLimit,
    EmptyQuote,
    NotFound,
    BadOccurrence,
    Ambiguous,
    CrossesParagraph,
    NoWords,
    TooManyWords,
    OverlapsEarlier,
}

impl DropReason {
    /// The string the spec uses.
    pub fn as_str(self) -> &'static str {
        match self {
            Self::OverTargetLimit => "over_target_limit",
            Self::EmptyQuote => "empty_quote",
            Self::NotFound => "not_found",
            Self::BadOccurrence => "bad_occurrence",
            Self::Ambiguous => "ambiguous",
            Self::CrossesParagraph => "crosses_paragraph",
            Self::NoWords => "no_words",
            Self::TooManyWords => "too_many_words",
            Self::OverlapsEarlier => "overlaps_earlier",
        }
    }
}

impl fmt::Display for DropReason {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.as_str())
    }
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Dropped {
    /// Index into the input targets.
    pub target: usize,
    pub reason: DropReason,
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Resolution<'a> {
    /// Lowercase hex SHA-256 of the source as UTF-8. Anchors are only valid for text with this hash.
    pub content_hash: String,
    pub anchors: Vec<Anchor<'a>>,
    pub dropped: Vec<Dropped>,
}

/// Lowercase hexadecimal SHA-256 of `text` encoded as UTF-8.
pub fn content_hash(text: &str) -> String {
    Sha256::digest(text.as_bytes())
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

/// A blank line is a line feed, then deleted characters and whitespace other than a line feed,
/// then a line feed.
fn has_blank_line(text: &[char]) -> bool {
    let mut after_line_feed = false;
    for &c in text {
        match c {
            '\n' if after_line_feed => return true,
            '\n' => after_line_feed = true,
            c if is_deleted(c) || is_space(c) => {}
            _ => after_line_feed = false,
        }
    }
    false
}

/// The number of maximal runs of word characters.
fn count_words(text: &[char]) -> usize {
    let mut words = 0;
    let mut in_word = false;
    for &c in text {
        let word = is_word(c);
        if word && !in_word {
            words += 1;
        }
        in_word = word;
    }
    words
}

fn overlaps(a: Span, b: Span) -> bool {
    a.start < b.end && b.start < a.end
}

/// Decides one target, given the anchors accepted so far.
fn decide(
    source: &Source<'_>,
    target: &Target<'_>,
    accepted: &[Anchor<'_>],
    limits: &Limits,
) -> Result<Span, DropReason> {
    if accepted.len() >= limits.max_targets {
        return Err(DropReason::OverTargetLimit);
    }
    let quote = Quote::new(target.quote).ok_or(DropReason::EmptyQuote)?;
    let matches = source.find(&quote);
    if matches.is_empty() {
        return Err(DropReason::NotFound);
    }
    let span = match target.occurrence {
        Some(index) => usize::try_from(index)
            .ok()
            .and_then(|i| matches.get(i))
            .ok_or(DropReason::BadOccurrence)?,
        None if matches.len() > 1 => return Err(DropReason::Ambiguous),
        None => matches.first().ok_or(DropReason::NotFound)?,
    };
    let text = source
        .chars()
        .get(span.start..span.end)
        .ok_or(DropReason::NotFound)?;
    if has_blank_line(text) {
        return Err(DropReason::CrossesParagraph);
    }
    match count_words(text) {
        0 => return Err(DropReason::NoWords),
        n if n > limits.max_words => return Err(DropReason::TooManyWords),
        _ => {}
    }
    if accepted.iter().any(|anchor| overlaps(anchor.span, *span)) {
        return Err(DropReason::OverlapsEarlier);
    }
    Ok(*span)
}

/// Resolves `targets` in order. Each is accepted as an anchor or dropped for the first rule that
/// applies, and a dropped target does not use up `max_targets`.
pub fn resolve<'a>(source: &Source<'a>, targets: &[Target<'_>], limits: &Limits) -> Resolution<'a> {
    let mut anchors: Vec<Anchor<'a>> = Vec::new();
    let mut dropped = Vec::new();
    for (index, target) in targets.iter().enumerate() {
        match decide(source, target, &anchors, limits) {
            Ok(span) => anchors.push(Anchor {
                target: index,
                span,
                slice: source.slice(span),
            }),
            Err(reason) => dropped.push(Dropped {
                target: index,
                reason,
            }),
        }
    }
    Resolution {
        content_hash: content_hash(source.text()),
        anchors,
        dropped,
    }
}
