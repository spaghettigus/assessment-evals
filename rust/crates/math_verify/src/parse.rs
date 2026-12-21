//! Reading one string in the spec's five steps: length, characters, letters, parsing, evaluation.
//! An earlier step always decides, so parsing builds a tree before anything is evaluated and a
//! parse error outranks an evaluation error wherever each sits in the string.
//!
//! Sums, products, quotient chains and runs of signs are held flat and handled in loops. Only
//! parentheses nest, and [`Limits::max_depth`] is capped by the spec, so no input can exhaust the
//! stack.

use std::collections::BTreeSet;

use num::{BigInt, BigRational, ToPrimitive, Zero};

use crate::limits::{Limit, Limits};
use crate::poly::Poly;

/// Why a string could not be turned into a polynomial.
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum Failure {
    Unreadable,
    AmbiguousDivision,
    DivisionByVariable,
    DivisionByZero,
    Limit(Limit),
}

impl From<Limit> for Failure {
    fn from(limit: Limit) -> Self {
        Self::Limit(limit)
    }
}

/// A string read to the end.
pub(crate) struct Read {
    /// The distinct letters written in the string, including ones that cancelled out.
    pub letters: BTreeSet<u8>,
    pub tree: Expr,
    pub poly: Poly,
}

/// Steps 1 to 5 for one string. `alphabet` is the letters of `given` when the string is an option,
/// and `None` when it is `given` itself.
pub(crate) fn read(
    text: &str,
    alphabet: Option<&BTreeSet<u8>>,
    limits: &Limits,
) -> Result<Read, Failure> {
    let letters = screen(text, alphabet, limits)?;
    let tree = parse(text, limits)?;
    let poly = tree.evaluate(limits)?;
    Ok(Read {
        letters,
        tree,
        poly,
    })
}

// ---- steps 1 to 3: length, characters, letters -------------------------------------------------

fn is_allowed(c: char) -> bool {
    c.is_ascii_digit()
        || c.is_ascii_lowercase()
        || matches!(c, ' ' | '+' | '-' | '*' | '/' | '^' | '(' | ')' | '.')
}

/// Returns the letters of `text`. For `given` (no `alphabet`) there may be at most `max_variables`
/// of them, and for an option each must be one that `given` has. The count is of letters as
/// written, before any parsing, so a word such as `two` is rejected as text and never read as the
/// product of three variables.
pub(crate) fn screen(
    text: &str,
    alphabet: Option<&BTreeSet<u8>>,
    limits: &Limits,
) -> Result<BTreeSet<u8>, Failure> {
    if text.chars().nth(limits.max_input_chars).is_some() {
        return Err(Limit::InputChars.into());
    }
    if !text.chars().all(is_allowed) {
        return Err(Failure::Unreadable);
    }
    let letters: BTreeSet<u8> = text.bytes().filter(u8::is_ascii_lowercase).collect();
    match alphabet {
        None if letters.len() > limits.max_variables => Err(Limit::Variables.into()),
        Some(alphabet) if !letters.is_subset(alphabet) => Err(Failure::Unreadable),
        _ => Ok(letters),
    }
}

// ---- step 4: parsing ---------------------------------------------------------------------------

#[derive(Debug, Clone, PartialEq, Eq)]
enum Token {
    /// `integer` is false when the literal had a decimal point, even if its value is whole.
    Number {
        value: BigRational,
        integer: bool,
    },
    Variable(u8),
    Plus,
    Minus,
    Star,
    Slash,
    Caret,
    Open,
    Close,
}

fn digit_run_end(chars: &[char], start: usize) -> usize {
    chars
        .iter()
        .skip(start)
        .take_while(|c| c.is_ascii_digit())
        .count()
        + start
}

fn number_token(whole: &str, fraction: Option<&str>) -> Result<Token, Failure> {
    let digits = format!("{whole}{}", fraction.unwrap_or(""));
    let numerator: BigInt = digits.parse().map_err(|_| Failure::Unreadable)?;
    let denominator = num::pow(BigInt::from(10u8), fraction.map_or(0, str::len));
    Ok(Token::Number {
        value: BigRational::new(numerator, denominator),
        integer: fraction.is_none(),
    })
}

/// Splits screened text into tokens. Spaces are dropped, and a `.` that is not between digits is
/// unreadable.
fn tokenize(text: &str) -> Result<Vec<Token>, Failure> {
    let chars: Vec<char> = text.chars().collect();
    let mut tokens = Vec::new();
    let mut i = 0;
    while let Some(&c) = chars.get(i) {
        match c {
            ' ' => i += 1,
            '0'..='9' => {
                let whole_end = digit_run_end(&chars, i);
                let whole: String = chars.iter().take(whole_end).skip(i).collect();
                if chars.get(whole_end) == Some(&'.') {
                    let fraction_end = digit_run_end(&chars, whole_end + 1);
                    if fraction_end == whole_end + 1 {
                        return Err(Failure::Unreadable);
                    }
                    let fraction: String = chars
                        .iter()
                        .take(fraction_end)
                        .skip(whole_end + 1)
                        .collect();
                    tokens.push(number_token(&whole, Some(&fraction))?);
                    i = fraction_end;
                } else {
                    tokens.push(number_token(&whole, None)?);
                    i = whole_end;
                }
            }
            'a'..='z' => {
                // `c` is ASCII lowercase here, so it fits in one byte.
                tokens.push(Token::Variable(c as u8));
                i += 1;
            }
            _ => {
                tokens.push(match c {
                    '+' => Token::Plus,
                    '-' => Token::Minus,
                    '*' => Token::Star,
                    '/' => Token::Slash,
                    '^' => Token::Caret,
                    '(' => Token::Open,
                    ')' => Token::Close,
                    _ => return Err(Failure::Unreadable),
                });
                i += 1;
            }
        }
    }
    Ok(tokens)
}

/// A sum of terms, with the sign that joins each term to the one before it.
pub(crate) struct Expr {
    pub first: Term,
    pub rest: Vec<(Sign, Term)>,
}

#[derive(Clone, Copy)]
pub(crate) enum Sign {
    Plus,
    Minus,
}

/// A product or quotient chain, left to right. A juxtaposed factor is a `Mul`.
pub(crate) struct Term {
    pub first: Unary,
    pub rest: Vec<(Op, Unary)>,
}

#[derive(Clone, Copy, PartialEq, Eq)]
pub(crate) enum Op {
    Mul,
    Div,
}

/// An operand with the net sign of the run of signs written before it.
pub(crate) struct Unary {
    negative: bool,
    pub power: Power,
}

pub(crate) struct Power {
    pub atom: Atom,
    pub exponent: Option<u64>,
}

pub(crate) enum Atom {
    Number(BigRational),
    Variable(u8),
    Group(Box<Expr>),
}

struct Parser<'a> {
    tokens: &'a [Token],
    pos: usize,
    depth: usize,
    limits: &'a Limits,
}

impl Parser<'_> {
    fn peek(&self) -> Option<&Token> {
        self.tokens.get(self.pos)
    }

    fn starts_factor(&self) -> bool {
        matches!(self.peek(), Some(Token::Variable(_) | Token::Open))
    }

    fn expr(&mut self) -> Result<Expr, Failure> {
        let first = self.term()?;
        let mut rest = Vec::new();
        loop {
            let sign = match self.peek() {
                Some(Token::Plus) => Sign::Plus,
                Some(Token::Minus) => Sign::Minus,
                _ => return Ok(Expr { first, rest }),
            };
            self.pos += 1;
            rest.push((sign, self.term()?));
        }
    }

    fn term(&mut self) -> Result<Term, Failure> {
        let first = self.unary()?;
        let mut rest = Vec::new();
        loop {
            match self.peek() {
                Some(Token::Star) => {
                    self.pos += 1;
                    rest.push((Op::Mul, self.unary()?));
                }
                Some(Token::Slash) => {
                    self.pos += 1;
                    rest.push((Op::Div, self.unary()?));
                    // `1/2x` reads either as (1/2)x or 1/(2x); refuse to pick.
                    if self.starts_factor() {
                        return Err(Failure::AmbiguousDivision);
                    }
                }
                Some(Token::Variable(_) | Token::Open) => rest.push((Op::Mul, self.unary()?)),
                // A number never juxtaposes: `2 3`, `x2` and `(x)2` are not products.
                Some(Token::Number { .. }) => return Err(Failure::Unreadable),
                _ => return Ok(Term { first, rest }),
            }
        }
    }

    fn unary(&mut self) -> Result<Unary, Failure> {
        let mut negative = false;
        while let Some(sign @ (Token::Plus | Token::Minus)) = self.peek() {
            negative ^= matches!(sign, Token::Minus);
            self.pos += 1;
        }
        Ok(Unary {
            negative,
            power: self.power()?,
        })
    }

    fn power(&mut self) -> Result<Power, Failure> {
        let atom = self.atom()?;
        if !matches!(self.peek(), Some(Token::Caret)) {
            return Ok(Power {
                atom,
                exponent: None,
            });
        }
        self.pos += 1;
        let Some(Token::Number {
            value,
            integer: true,
        }) = self.peek()
        else {
            return Err(Failure::Unreadable);
        };
        let exponent = value
            .to_integer()
            .to_u64()
            .filter(|e| *e <= self.limits.max_exponent)
            .ok_or(Failure::Limit(Limit::Exponent))?;
        self.pos += 1;
        Ok(Power {
            atom,
            exponent: Some(exponent),
        })
    }

    fn atom(&mut self) -> Result<Atom, Failure> {
        match self.peek() {
            Some(Token::Number { value, .. }) => {
                let atom = Atom::Number(value.clone());
                self.pos += 1;
                Ok(atom)
            }
            Some(&Token::Variable(letter)) => {
                self.pos += 1;
                Ok(Atom::Variable(letter))
            }
            Some(Token::Open) => {
                if self.depth >= self.limits.max_depth {
                    return Err(Failure::Limit(Limit::Depth));
                }
                self.pos += 1;
                self.depth += 1;
                let inner = self.expr()?;
                if !matches!(self.peek(), Some(Token::Close)) {
                    return Err(Failure::Unreadable);
                }
                self.pos += 1;
                self.depth -= 1;
                Ok(Atom::Group(Box::new(inner)))
            }
            _ => Err(Failure::Unreadable),
        }
    }
}

/// Step 4 for screened text.
pub(crate) fn parse(text: &str, limits: &Limits) -> Result<Expr, Failure> {
    let tokens = tokenize(text)?;
    let mut parser = Parser {
        tokens: &tokens,
        pos: 0,
        depth: 0,
        limits,
    };
    let tree = parser.expr()?;
    if parser.pos == tokens.len() {
        Ok(tree)
    } else {
        Err(Failure::Unreadable)
    }
}

// ---- step 5: evaluation ------------------------------------------------------------------------

impl Expr {
    pub(crate) fn evaluate(&self, limits: &Limits) -> Result<Poly, Failure> {
        let mut acc = self.first.evaluate(limits)?;
        for (sign, term) in &self.rest {
            let value = term.evaluate(limits)?;
            acc = match sign {
                Sign::Plus => acc.add(&value),
                Sign::Minus => acc.sub(&value),
            }
            .checked(limits)?;
        }
        Ok(acc)
    }
}

impl Term {
    fn evaluate(&self, limits: &Limits) -> Result<Poly, Failure> {
        let mut acc = self.first.evaluate(limits)?;
        for (op, factor) in &self.rest {
            let value = factor.evaluate(limits)?;
            acc = match op {
                Op::Mul => acc.mul(&value, limits)?,
                Op::Div => {
                    let Some(divisor) = value.as_constant() else {
                        return Err(Failure::DivisionByVariable);
                    };
                    if divisor.is_zero() {
                        return Err(Failure::DivisionByZero);
                    }
                    acc.scale(&divisor.recip()).checked(limits)?
                }
            };
        }
        Ok(acc)
    }
}

impl Unary {
    fn evaluate(&self, limits: &Limits) -> Result<Poly, Failure> {
        let base = self.power.atom.evaluate(limits)?;
        let value = match self.power.exponent {
            Some(exponent) => base.pow(exponent, limits)?,
            None => base,
        };
        Ok(if self.negative { value.neg() } else { value })
    }
}

impl Atom {
    pub(crate) fn evaluate(&self, limits: &Limits) -> Result<Poly, Failure> {
        match self {
            Self::Number(value) => Ok(Poly::constant(value.clone()).checked(limits)?),
            Self::Variable(letter) => Ok(Poly::variable(*letter).checked(limits)?),
            Self::Group(inner) => inner.evaluate(limits),
        }
    }
}
