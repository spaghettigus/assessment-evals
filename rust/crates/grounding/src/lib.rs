//! Checks that a quotation attributed to a source text is really in that text, and resolves it to
//! an exact span.
//!
//! A difference in typography (curly quotes, dashes, line breaks, zero-width characters) is
//! accepted and nothing else is. Every offset is a code point index into the original source, and
//! a returned slice is always the source's own text, never the folded comparison form.

mod resolve;
mod source;
mod text;

pub use resolve::{Anchor, DropReason, Dropped, Limits, Resolution, Target, content_hash, resolve};
pub use source::{Source, Span};

/// Where a quote was found.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub struct Found<'a> {
    pub span: Span,
    /// The source's own text for `span`.
    pub slice: &'a str,
    /// How many places the quote occurs.
    pub occurrences: usize,
}

/// Whether `quote` is in `source` at all. Any one occurrence proves it, and the first is reported.
pub fn verify<'a>(source: &Source<'a>, quote: &str) -> Option<Found<'a>> {
    let matches = source.matches(quote);
    let span = *matches.first()?;
    Some(Found {
        span,
        slice: source.slice(span),
        occurrences: matches.len(),
    })
}
