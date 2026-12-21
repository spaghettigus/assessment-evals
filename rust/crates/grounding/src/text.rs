//! Character classes and the folding that makes typography irrelevant to a match.

use unicode_general_category::{GeneralCategory, get_general_category};

/// A word character has a Unicode general category that starts with `L`, `M` or `N`. Marks count
/// so that a combining accent or a vowel sign never separates a letter from its word.
pub(crate) fn is_word(c: char) -> bool {
    use GeneralCategory::{
        DecimalNumber, EnclosingMark, LetterNumber, LowercaseLetter, ModifierLetter,
        NonspacingMark, OtherLetter, OtherNumber, SpacingMark, TitlecaseLetter, UppercaseLetter,
    };
    matches!(
        get_general_category(c),
        UppercaseLetter
            | LowercaseLetter
            | TitlecaseLetter
            | ModifierLetter
            | OtherLetter
            | NonspacingMark
            | SpacingMark
            | EnclosingMark
            | DecimalNumber
            | LetterNumber
            | OtherNumber
    )
}

/// The spec's whitespace set. It is narrower than `char::is_whitespace`: no U+000B, U+000C or U+0085.
pub(crate) fn is_space(c: char) -> bool {
    matches!(
        c,
        '\t' | '\n' | '\r' | ' ' | '\u{a0}' | '\u{2002}'..='\u{200a}' | '\u{202f}' | '\u{3000}'
    )
}

/// Zero-width characters and the soft hyphen, which fold to nothing.
pub(crate) fn is_deleted(c: char) -> bool {
    matches!(
        c,
        '\u{200b}' | '\u{200c}' | '\u{200d}' | '\u{2060}' | '\u{feff}' | '\u{ad}'
    )
}

/// A text in comparison form. `origins[i]` is the half-open range of original code points that
/// produced `chars[i]`.
pub(crate) struct Folded {
    pub chars: Vec<char>,
    pub origins: Vec<(usize, usize)>,
}

impl Folded {
    /// Whether a boundary before folded character `index` falls inside one original code point,
    /// which only an ellipsis (three characters from one) can cause.
    pub(crate) fn splits_origin(&self, index: usize) -> bool {
        match (index.checked_sub(1), self.origins.get(index)) {
            (Some(before), Some(origin)) => self.origins.get(before) == Some(origin),
            _ => false,
        }
    }
}

pub(crate) fn fold(text: &[char]) -> Folded {
    let mut folded = Folded {
        chars: Vec::with_capacity(text.len()),
        origins: Vec::with_capacity(text.len()),
    };
    // True while inside a whitespace run, including past deleted characters in the middle of it.
    let mut in_space_run = false;
    for (i, &c) in text.iter().enumerate() {
        if is_space(c) {
            match (in_space_run, folded.origins.last_mut()) {
                (true, Some(origin)) => origin.1 = i + 1,
                _ => {
                    folded.chars.push(' ');
                    folded.origins.push((i, i + 1));
                    in_space_run = true;
                }
            }
            continue;
        }
        if is_deleted(c) {
            continue;
        }
        in_space_run = false;
        let replacement = match c {
            '\u{2018}' | '\u{2019}' | '\u{201a}' | '\u{2032}' => "'",
            '\u{201c}' | '\u{201d}' | '\u{201e}' | '\u{2033}' | '\u{ab}' | '\u{bb}' => "\"",
            '\u{2010}'..='\u{2014}' | '\u{2212}' => "-",
            '\u{2026}' => "...",
            _ => "",
        };
        if replacement.is_empty() {
            folded.chars.push(c);
            folded.origins.push((i, i + 1));
        } else {
            for r in replacement.chars() {
                folded.chars.push(r);
                folded.origins.push((i, i + 1));
            }
        }
    }
    folded
}
