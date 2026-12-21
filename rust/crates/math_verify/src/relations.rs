//! The five relations a claim can state between `given` and an option.

use std::collections::{BTreeMap, BTreeSet};
use std::str::FromStr;

use num::{BigInt, BigRational, Integer, One, Zero};

use crate::factor::{Completeness, completeness};
use crate::limits::Limits;
use crate::parse::{self, Failure};
use crate::poly::Poly;
use crate::{CheckResult, Reason};

/// How an option is compared with `given`.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Relation {
    /// Both sides are numbers and equal.
    Value,
    /// Both sides are the same polynomial.
    Equivalent,
    /// The same number, written as an integer or a fraction in lowest terms.
    Reduced,
    /// The same polynomial, written as a complete product of factors.
    Factored,
    /// The option names values that satisfy the equation `given`.
    Solution,
}

/// The text is not one of the relation names in the spec.
#[derive(Debug, Clone, PartialEq, Eq)]
pub struct UnknownRelation(pub String);

impl std::fmt::Display for UnknownRelation {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "unknown relation `{}`", self.0)
    }
}

impl std::error::Error for UnknownRelation {}

impl FromStr for Relation {
    type Err = UnknownRelation;

    fn from_str(text: &str) -> Result<Self, Self::Err> {
        match text {
            "value" => Ok(Self::Value),
            "equivalent" => Ok(Self::Equivalent),
            "reduced" => Ok(Self::Reduced),
            "factored" => Ok(Self::Factored),
            "solution" => Ok(Self::Solution),
            other => Err(UnknownRelation(other.to_owned())),
        }
    }
}

/// A check result plus the number of distinct solutions a matching `solution` option names.
/// The count is 0 for every other relation and for every result that is not a match.
pub(crate) struct Judgement {
    pub result: CheckResult,
    pub solutions: usize,
}

impl Judgement {
    fn matched(solutions: usize) -> Self {
        Self {
            result: CheckResult::Match,
            solutions,
        }
    }

    fn no_match(reason: Reason) -> Self {
        Self {
            result: CheckResult::NoMatch(reason),
            solutions: 0,
        }
    }

    fn skipped(reason: Reason) -> Self {
        Self {
            result: CheckResult::Skipped(reason),
            solutions: 0,
        }
    }

    fn from_equal(equal: bool) -> Self {
        if equal {
            Self::matched(0)
        } else {
            Self::no_match(Reason::DifferentValue)
        }
    }
}

pub(crate) fn judge(relation: Relation, given: &str, option: &str, limits: &Limits) -> Judgement {
    run(relation, given, option, limits).unwrap_or_else(Judgement::skipped)
}

/// `Err` is a skip: the input could not be read or hit a limit. `given` is read in full and then
/// the option, so a string that cannot be read outranks every condition of the relation itself.
fn run(
    relation: Relation,
    given: &str,
    option: &str,
    limits: &Limits,
) -> Result<Judgement, Reason> {
    let read_both = || -> Result<_, Failure> {
        let given = parse::read(given, None, limits)?;
        let option = parse::read(option, Some(&given.letters), limits)?;
        Ok((given.poly, option))
    };
    match relation {
        Relation::Value => {
            let (given, option) = read_both()?;
            let (given, option) = numbers(&given, &option.poly)?;
            Ok(Judgement::from_equal(given == option))
        }
        Relation::Equivalent => {
            let (given, option) = read_both()?;
            Ok(Judgement::from_equal(given == option.poly))
        }
        Relation::Reduced => {
            let (given, parsed) = read_both()?;
            let (given, parsed) = numbers(&given, &parsed.poly)?;
            Ok(if given != parsed {
                Judgement::no_match(Reason::DifferentValue)
            } else if is_lowest_terms(option) {
                Judgement::matched(0)
            } else {
                Judgement::no_match(Reason::NotReduced)
            })
        }
        Relation::Factored => {
            let (given, option) = read_both()?;
            if given != option.poly {
                return Ok(Judgement::no_match(Reason::DifferentValue));
            }
            Ok(match completeness(&option.tree, limits)? {
                Completeness::Reducible => Judgement::no_match(Reason::NotFullyFactored),
                Completeness::Undecided => Judgement::skipped(Reason::CannotDecideFactor),
                Completeness::Complete => Judgement::matched(0),
            })
        }
        Relation::Solution => solution(given, option, limits),
    }
}

/// Both values, or `not_numeric` when either has a variable left in it.
fn numbers(given: &Poly, option: &Poly) -> Result<(BigRational, BigRational), Reason> {
    match (given.as_constant(), option.as_constant()) {
        (Some(given), Some(option)) => Ok((given, option)),
        _ => Err(Reason::NotNumeric),
    }
}

/// After removing spaces: `-?digits`, or `-?digits/digits` with a denominator above 1 that shares
/// no factor with the numerator.
fn is_lowest_terms(option: &str) -> bool {
    let compact: String = option.chars().filter(|c| *c != ' ').collect();
    let body = compact.strip_prefix('-').unwrap_or(&compact);
    let digits = |s: &str| !s.is_empty() && s.chars().all(|c| c.is_ascii_digit());
    match body.split_once('/') {
        None => digits(body),
        Some((numerator, denominator)) => {
            if !digits(numerator) || !digits(denominator) {
                return false;
            }
            match (numerator.parse::<BigInt>(), denominator.parse::<BigInt>()) {
                (Ok(n), Ok(d)) => d > BigInt::one() && n.gcd(&d).is_one(),
                _ => false,
            }
        }
    }
}

// ---- solution ----------------------------------------------------------------------------------

#[derive(Clone, Copy)]
enum Separator {
    Or,
    And,
    Comma,
}

/// Splits the option at the words `or` and `and` and the character `,`. Only a whole run of
/// lowercase letters is a word, so `xor` is not a separator. There is one more text than separator.
fn split_at_separators(option: &str) -> (Vec<String>, Vec<Separator>) {
    let chars: Vec<char> = option.chars().collect();
    let mut texts = Vec::new();
    let mut separators = Vec::new();
    let mut current = String::new();
    let mut i = 0;
    while let Some(&c) = chars.get(i) {
        let separator = if c.is_ascii_lowercase() {
            let run: String = chars
                .iter()
                .skip(i)
                .take_while(|c| c.is_ascii_lowercase())
                .collect();
            i += run.len();
            let separator = match run.as_str() {
                "or" => Some(Separator::Or),
                "and" => Some(Separator::And),
                _ => None,
            };
            if separator.is_none() {
                current.push_str(&run);
            }
            separator
        } else {
            i += 1;
            if c == ',' {
                Some(Separator::Comma)
            } else {
                current.push(c);
                None
            }
        };
        if let Some(separator) = separator {
            texts.push(std::mem::take(&mut current));
            separators.push(separator);
        }
    }
    texts.push(current);
    (texts, separators)
}

/// The option with every separator, `=` and `±` replaced by spaces of the same width, which is
/// the text that steps 1 to 3 of the reading order are applied to.
fn blank_separators(texts: &[String], separators: &[Separator]) -> String {
    let blank = |c: char| if matches!(c, '=' | '±') { ' ' } else { c };
    let mut blanked = String::new();
    for (text, separator) in texts.iter().zip(separators.iter().map(Some).chain([None])) {
        blanked.extend(text.chars().map(blank));
        blanked.push_str(match separator {
            Some(Separator::Or) => "  ",
            Some(Separator::And) => "   ",
            Some(Separator::Comma) => " ",
            None => "",
        });
    }
    blanked
}

/// One assignment: `name = ±value`, or a bare `±value`, with its value read.
struct Assignment {
    name: Option<u8>,
    plus_minus: bool,
    value: BigRational,
}

/// What step 2 makes of one assignment's text, before its value is read.
struct Written<'a> {
    name: Option<u8>,
    plus_minus: bool,
    value: &'a str,
}

/// Step 2: a name must be exactly one letter and no side may be empty.
fn split_assignment(text: &str) -> Result<Written<'_>, Reason> {
    let parts: Vec<&str> = text.split('=').collect();
    let (name, value) = match parts.as_slice() {
        [value] => (None, *value),
        [name, value] => (Some(name.trim_matches(' ')), *value),
        _ => return Err(Reason::Unreadable),
    };
    let name = name
        .map(|name| match name.as_bytes() {
            [letter] if letter.is_ascii_lowercase() => Ok(*letter),
            _ => Err(Reason::Unreadable),
        })
        .transpose()?;
    let value = value.trim_matches(' ');
    let (plus_minus, value) = match value.strip_prefix('±') {
        Some(rest) => (true, rest.trim_start_matches(' ')),
        None => (false, value),
    };
    if value.is_empty() {
        return Err(Reason::Unreadable);
    }
    Ok(Written {
        name,
        plus_minus,
        value,
    })
}

/// `Err` is a skip. The reading order for an option here is the spec's five steps, and the first
/// failure decides.
fn solution(given: &str, option: &str, limits: &Limits) -> Result<Judgement, Reason> {
    // `given` is the whole equation for steps 1 to 3. Having any other number of `=` than one is
    // a parsing fault of `given`, so it is decided before the sides or the option are read.
    let letters = parse::screen(&given.replace('=', " "), None, limits)?;
    let Some((left, right)) = given
        .split_once('=')
        .filter(|(_, right)| !right.contains('='))
    else {
        return Err(Reason::NotAnEquation);
    };
    // Both sides are parsed before either is evaluated, because a parsing fault decides first.
    let (left, right) = (parse::parse(left, limits)?, parse::parse(right, limits)?);
    let (left, right) = (left.evaluate(limits)?, right.evaluate(limits)?);
    // The difference is a value like any other, so a failure here is a failure to read `given`.
    let difference = left.sub(&right).checked(limits)?;
    let needed = difference.variables();

    let (texts, separators) = split_at_separators(option);
    parse::screen(
        &blank_separators(&texts, &separators),
        Some(&letters),
        limits,
    )?;

    // Step 2, over every assignment before any value is read.
    let mut written = Vec::new();
    let mut alternative = Vec::new();
    for (text, before) in texts
        .iter()
        .zip(std::iter::once(None).chain(separators.iter().map(Some)))
    {
        if matches!(before, Some(Separator::Or)) {
            written.push(std::mem::take(&mut alternative));
        }
        alternative.push(split_assignment(text)?);
    }
    written.push(alternative);

    // Step 3.
    let alternatives = written
        .iter()
        .map(|alternative| {
            alternative
                .iter()
                .map(|piece| {
                    let value = parse::parse(piece.value, limits)?
                        .evaluate(limits)?
                        .as_constant()
                        .ok_or(Reason::NotNumeric)?;
                    Ok(Assignment {
                        name: piece.name,
                        plus_minus: piece.plus_minus,
                        value,
                    })
                })
                .collect::<Result<Vec<_>, Reason>>()
        })
        .collect::<Result<Vec<_>, Reason>>()?;

    // Step 4. A bare value stands for the equation's variable when it has exactly one.
    let only = needed.first().copied().filter(|_| needed.len() == 1);
    let mut readings: BTreeSet<BTreeMap<u8, BigRational>> = BTreeSet::new();
    for alternative in alternatives {
        let mut assigned = BTreeSet::new();
        let mut named = Vec::new();
        for assignment in alternative {
            let variable = assignment
                .name
                .or(only)
                .ok_or(Reason::IncompleteAssignment)?;
            assigned.insert(variable);
            named.push((variable, assignment));
        }
        if assigned.len() != named.len() || assigned != needed {
            return Err(Reason::IncompleteAssignment);
        }
        readings.extend(expand_plus_minus(&named));
    }

    // Step 5.
    for values in &readings {
        let result = difference
            .eval(values)
            .ok_or(Reason::IncompleteAssignment)?;
        if !result.is_zero() {
            return Ok(Judgement::no_match(Reason::DifferentValue));
        }
    }
    Ok(Judgement::matched(readings.len()))
}

/// Each `±` doubles the alternative into its positive and negative reading.
fn expand_plus_minus(assignments: &[(u8, Assignment)]) -> Vec<BTreeMap<u8, BigRational>> {
    let mut readings = vec![BTreeMap::new()];
    for (variable, assignment) in assignments {
        readings = readings
            .into_iter()
            .flat_map(|reading: BTreeMap<u8, BigRational>| {
                let mut signs = vec![assignment.value.clone()];
                if assignment.plus_minus {
                    signs.push(-assignment.value.clone());
                }
                signs.into_iter().map(move |value| {
                    let mut next = reading.clone();
                    next.insert(*variable, value);
                    next
                })
            })
            .collect();
    }
    readings
}
