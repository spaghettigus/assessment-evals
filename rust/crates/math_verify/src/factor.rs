//! Whether an option for the `factored` relation is completely factored. Its factors are listed
//! from the parsed expression and never from its characters, so `2*(x+1)`, `2(x+1)` and
//! `(2)((x+1))` list the same factors.

use num::{BigInt, Integer, One, Zero};

use crate::limits::Limits;
use crate::parse::{Atom, Expr, Failure, Op, Term, Unary};
use crate::poly::Poly;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub(crate) enum Completeness {
    Complete,
    /// Some factor can be factored further.
    Reducible,
    /// No factor is reducible, but some cannot be decided.
    Undecided,
}

/// One entry of the factor list, before it is classified.
enum Operand<'a> {
    /// A number literal, with its sign and any parentheses around it ignored.
    Number,
    /// A sum of two or more terms.
    Sum(&'a Expr),
    /// A variable, a group, or the base of a power.
    Base(&'a Atom),
    /// A product with a division in it, which has no factor list.
    Quotient,
}

/// Parentheses and signs do not change what an operand is. A group that holds a product gives
/// that product's operands. A power contributes its base, and a base that is a product contributes
/// its operands by the same rules, except that a number among them is a factor and not a leading
/// constant (`(2x)^2` has the factors `2` and `x`, and `2` cannot be decided).
fn push_operands<'a>(expr: &'a Expr, in_power: bool, out: &mut Vec<Operand<'a>>) {
    if !expr.rest.is_empty() {
        out.push(Operand::Sum(expr));
    } else {
        push_term(&expr.first, in_power, out);
    }
}

fn push_term<'a>(term: &'a Term, in_power: bool, out: &mut Vec<Operand<'a>>) {
    if term.rest.iter().any(|(op, _)| *op == Op::Div) {
        out.push(Operand::Quotient);
        return;
    }
    push_unary(&term.first, in_power, out);
    for (_, unary) in &term.rest {
        push_unary(unary, in_power, out);
    }
}

fn push_unary<'a>(unary: &'a Unary, in_power: bool, out: &mut Vec<Operand<'a>>) {
    let power = &unary.power;
    match (&power.atom, power.exponent) {
        (Atom::Group(inner), exponent) => {
            push_operands(inner, in_power || exponent.is_some(), out);
        }
        (Atom::Number(_), None) if !in_power => out.push(Operand::Number),
        (atom, _) => out.push(Operand::Base(atom)),
    }
}

/// Classifies the factors of `tree`. A reducible factor outranks one that cannot be decided.
pub(crate) fn completeness(tree: &Expr, limits: &Limits) -> Result<Completeness, Failure> {
    let mut operands = Vec::new();
    push_operands(tree, false, &mut operands);
    // The first operand is the leading constant when it is a number literal, and is set aside.
    let leading = usize::from(matches!(operands.first(), Some(Operand::Number)));
    let mut result = Completeness::Complete;
    for operand in operands.iter().skip(leading) {
        let class = match operand {
            Operand::Number | Operand::Quotient => Class::Undecided,
            Operand::Sum(expr) => classify(&expr.evaluate(limits)?),
            Operand::Base(atom) => classify(&atom.evaluate(limits)?),
        };
        match class {
            Class::Reducible => return Ok(Completeness::Reducible),
            Class::Undecided => result = Completeness::Undecided,
            Class::Irreducible => {}
        }
    }
    Ok(result)
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
enum Class {
    Irreducible,
    Reducible,
    Undecided,
}

/// Applies the spec's rules in order. Only integer-coefficient polynomials of degree 1 and
/// single-variable quadratics can be decided.
fn classify(base: &Poly) -> Class {
    let variables = base.variables();
    let Some(coefficients) = base.integer_coefficients() else {
        return Class::Undecided;
    };
    if variables.is_empty() {
        return Class::Undecided;
    }
    let divisor = coefficients
        .iter()
        .fold(BigInt::zero(), |acc, c| acc.gcd(c));
    if divisor > BigInt::one() {
        return Class::Reducible;
    }
    match (base.degree(), variables.iter().next()) {
        (1, _) => Class::Irreducible,
        (2, Some(&letter)) if variables.len() == 1 => {
            let coefficient = |exponent: u64| {
                let monomial = if exponent == 0 {
                    Vec::new()
                } else {
                    vec![(letter, exponent)]
                };
                base.coefficient(&monomial).to_integer()
            };
            let (a, b, c) = (coefficient(2), coefficient(1), coefficient(0));
            let discriminant = &b * &b - BigInt::from(4) * a * c;
            if is_perfect_square(&discriminant) {
                Class::Reducible
            } else {
                Class::Irreducible
            }
        }
        _ => Class::Undecided,
    }
}

fn is_perfect_square(value: &BigInt) -> bool {
    if value < &BigInt::zero() {
        return false;
    }
    let root = value.sqrt();
    &root * &root == *value
}
