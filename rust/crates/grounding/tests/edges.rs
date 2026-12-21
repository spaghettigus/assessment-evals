//! Folding corner cases the vectors do not pin down.

use grounding::{Source, verify};

fn found(source: &str, quote: &str) -> Option<(usize, usize, String, bool)> {
    let source = Source::new(source);
    verify(&source, quote).map(|f| {
        (
            f.span.start,
            f.span.end,
            f.slice.to_owned(),
            f.span.matched_folded,
        )
    })
}

#[test]
fn a_deleted_character_between_spaces_belongs_to_the_run() {
    let hit = found("a \u{200b} b", "a b");
    assert_eq!(hit, Some((0, 5, "a \u{200b} b".to_owned(), true)));
}

#[test]
fn a_long_source_with_a_near_miss_quote_is_not_found() {
    let source = "a".repeat(100_000);
    let quote = format!("{}b", "a".repeat(50_000));
    assert_eq!(found(&source, &quote), None);
}
