//! Size limits for untrusted input, and the name of the limit that was hit.

use crate::CallerError;

/// The largest `max_input_chars` a caller may ask for.
pub const MAX_INPUT_CHARS_CEILING: usize = 4096;
/// The largest `max_depth` a caller may ask for. The parser recurses once per parenthesis, so
/// the ceiling is what lets every caller's stack survive any input.
pub const MAX_DEPTH_CEILING: usize = 100;

/// Limits on the work one input may ask for. Every field has the spec's default;
/// callers override the ones they need with struct update syntax.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Limits {
    /// Length of any input string, in code points. At most [`MAX_INPUT_CHARS_CEILING`].
    pub max_input_chars: usize,
    /// Parenthesis nesting depth. At most [`MAX_DEPTH_CEILING`].
    pub max_depth: usize,
    /// Largest exponent literal.
    pub max_exponent: u64,
    /// Bit length of any numerator or denominator.
    pub max_number_bits: u64,
    /// Distinct letters written in `given`.
    pub max_variables: usize,
    /// Total degree of any polynomial.
    pub max_degree: u64,
    /// Terms in any polynomial.
    pub max_terms: usize,
}

impl Default for Limits {
    fn default() -> Self {
        Self {
            max_input_chars: 256,
            max_depth: 32,
            max_exponent: 32,
            max_number_bits: 256,
            max_variables: 3,
            max_degree: 16,
            max_terms: 128,
        }
    }
}

impl Limits {
    /// A limit above its ceiling is a mistake by the caller and not a result.
    pub(crate) fn validate(&self) -> Result<(), CallerError> {
        for (limit, value, ceiling) in [
            (
                "max_input_chars",
                self.max_input_chars,
                MAX_INPUT_CHARS_CEILING,
            ),
            ("max_depth", self.max_depth, MAX_DEPTH_CEILING),
        ] {
            if value > ceiling {
                return Err(CallerError::LimitAboveCeiling {
                    limit,
                    value,
                    ceiling,
                });
            }
        }
        Ok(())
    }
}

/// The limit that stopped a computation.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Limit {
    InputChars,
    Depth,
    Exponent,
    NumberBits,
    Variables,
    Degree,
    Terms,
}
