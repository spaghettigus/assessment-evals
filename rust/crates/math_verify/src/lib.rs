//! Exact checking of computed multiple-choice answer keys.
//!
//! A question writer states a claim beside the question: a [`Relation`] and a `given` expression.
//! [`check`] says whether one option satisfies it, and [`verify_claim`] says whether the option
//! marked correct does and no other option also does. Arithmetic is exact (rational numbers and
//! polynomials), and a string the module cannot read is skipped, never marked wrong.

mod claim;
mod factor;
mod limits;
mod parse;
mod poly;
mod relations;

use std::fmt;

pub use claim::{Claim, verify_claim};
pub use limits::{Limit, Limits, MAX_DEPTH_CEILING, MAX_INPUT_CHARS_CEILING};
pub use relations::{Relation, UnknownRelation};

use parse::Failure;

/// Why a check or a claim ended in something other than a plain match or verification.
/// [`Reason::as_str`] gives the string the spec uses.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Reason {
    Unreadable,
    AmbiguousDivision,
    DivisionByVariable,
    DivisionByZero,
    NotNumeric,
    NotAnEquation,
    IncompleteAssignment,
    DifferentValue,
    NotReduced,
    NotFullyFactored,
    CannotDecideFactor,
    GivenNotInStem,
    KeyDoesNotMatch,
    SecondCorrectOption,
    KeySkipped,
    OptionSkipped,
    /// A size limit was exceeded.
    Limit(Limit),
}

impl Reason {
    pub fn as_str(self) -> &'static str {
        match self {
            Self::Unreadable => "unreadable",
            Self::AmbiguousDivision => "ambiguous_division",
            Self::DivisionByVariable => "division_by_variable",
            Self::DivisionByZero => "division_by_zero",
            Self::NotNumeric => "not_numeric",
            Self::NotAnEquation => "not_an_equation",
            Self::IncompleteAssignment => "incomplete_assignment",
            Self::DifferentValue => "different_value",
            Self::NotReduced => "not_reduced",
            Self::NotFullyFactored => "not_fully_factored",
            Self::CannotDecideFactor => "cannot_decide_factor",
            Self::GivenNotInStem => "given_not_in_stem",
            Self::KeyDoesNotMatch => "key_does_not_match",
            Self::SecondCorrectOption => "second_correct_option",
            Self::KeySkipped => "key_skipped",
            Self::OptionSkipped => "option_skipped",
            Self::Limit(limit) => match limit {
                Limit::InputChars => "limit:input_chars",
                Limit::Depth => "limit:depth",
                Limit::Exponent => "limit:exponent",
                Limit::NumberBits => "limit:number_bits",
                Limit::Variables => "limit:variables",
                Limit::Degree => "limit:degree",
                Limit::Terms => "limit:terms",
            },
        }
    }
}

impl fmt::Display for Reason {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.write_str(self.as_str())
    }
}

impl From<Limit> for Reason {
    fn from(limit: Limit) -> Self {
        Self::Limit(limit)
    }
}

impl From<Failure> for Reason {
    fn from(failure: Failure) -> Self {
        match failure {
            Failure::Unreadable => Self::Unreadable,
            Failure::AmbiguousDivision => Self::AmbiguousDivision,
            Failure::DivisionByVariable => Self::DivisionByVariable,
            Failure::DivisionByZero => Self::DivisionByZero,
            Failure::Limit(limit) => Self::Limit(limit),
        }
    }
}

/// The outcome of comparing one option with `given`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CheckResult {
    Match,
    /// Both strings were read and the option does not satisfy the relation.
    NoMatch(Reason),
    /// A string could not be read, or a limit was hit. The caller keeps the question for a person.
    Skipped(Reason),
}

/// The outcome for a whole question.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum ClaimResult {
    Verified,
    /// The key is wrong, or a second option is also correct.
    Rejected(Reason),
    Skipped(Reason),
}

/// A mistake by the caller. It is an error and never a result, because no input can cause it.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum CallerError {
    /// `key` is not an index into the options.
    KeyOutOfRange { key: usize, options: usize },
    /// A limit is above the ceiling the spec sets for it.
    LimitAboveCeiling {
        limit: &'static str,
        value: usize,
        ceiling: usize,
    },
}

impl fmt::Display for CallerError {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::KeyOutOfRange { key, options } => {
                write!(f, "key {key} is out of range for {options} options")
            }
            Self::LimitAboveCeiling {
                limit,
                value,
                ceiling,
            } => write!(f, "{limit} is {value}, above its ceiling of {ceiling}"),
        }
    }
}

impl std::error::Error for CallerError {}

/// Checks `option` against `given` under `relation`.
pub fn check(
    relation: Relation,
    given: &str,
    option: &str,
    limits: &Limits,
) -> Result<CheckResult, CallerError> {
    limits.validate()?;
    Ok(relations::judge(relation, given, option, limits).result)
}
