//! Checking a whole question: the key must satisfy the claim and no other option may.

use crate::limits::Limits;
use crate::relations::{Relation, judge};
use crate::{CallerError, CheckResult, ClaimResult, Reason};

/// A claim a question writer states beside a multiple-choice question.
#[derive(Debug, Clone, Copy)]
pub struct Claim<'a> {
    /// The question text. When present, `given` must occur in it.
    pub stem: Option<&'a str>,
    pub relation: Relation,
    pub given: &'a str,
    pub options: &'a [String],
    /// Index into `options` of the option marked correct.
    pub key: usize,
}

/// The characters that count as whitespace when `given` is looked for in the stem. `char::is_whitespace`
/// is wider (it takes U+000B, U+000C, U+0085 and U+2028), and the spec lists these exactly.
fn is_space(c: char) -> bool {
    matches!(
        c,
        '\t' | '\n' | '\r' | ' ' | '\u{a0}' | '\u{2002}'..='\u{200a}' | '\u{202f}' | '\u{3000}'
    )
}

fn without_whitespace(text: &str) -> String {
    text.chars().filter(|c| !is_space(*c)).collect()
}

/// Decides whether the key is right and unique. A decisive disagreement outranks an option that
/// could not be read, so every option is checked before any skip is reported.
pub fn verify_claim(claim: &Claim<'_>, limits: &Limits) -> Result<ClaimResult, CallerError> {
    limits.validate()?;
    let Some(key_text) = claim.options.get(claim.key) else {
        return Err(CallerError::KeyOutOfRange {
            key: claim.key,
            options: claim.options.len(),
        });
    };
    // Without this a writer could attach a true claim about some other expression.
    if let Some(stem) = claim.stem
        && !without_whitespace(stem).contains(&without_whitespace(claim.given))
    {
        return Ok(ClaimResult::Skipped(Reason::GivenNotInStem));
    }

    let key = judge(claim.relation, claim.given, key_text, limits);
    let key_skipped = match key.result {
        CheckResult::NoMatch(_) => {
            return Ok(ClaimResult::Rejected(Reason::KeyDoesNotMatch));
        }
        CheckResult::Skipped(_) => true,
        CheckResult::Match => false,
    };

    let mut option_skipped = false;
    for (index, text) in claim.options.iter().enumerate() {
        if index == claim.key {
            continue;
        }
        let other = judge(claim.relation, claim.given, text, limits);
        match other.result {
            // `x = 3` beside the key `x = ±3` satisfies the equation but names fewer values: an
            // incomplete answer, not a second correct one. The comparison needs a key that matched.
            CheckResult::Match
                if claim.relation == Relation::Solution
                    && !key_skipped
                    && other.solutions < key.solutions => {}
            CheckResult::Match => return Ok(ClaimResult::Rejected(Reason::SecondCorrectOption)),
            CheckResult::Skipped(_) => option_skipped = true,
            CheckResult::NoMatch(_) => {}
        }
    }

    Ok(if key_skipped {
        ClaimResult::Skipped(Reason::KeySkipped)
    } else if option_skipped {
        ClaimResult::Skipped(Reason::OptionSkipped)
    } else {
        ClaimResult::Verified
    })
}
