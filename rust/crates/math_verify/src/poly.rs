//! Polynomials with exact rational coefficients, with every operation bounded by [`Limits`].

use std::collections::btree_map::Entry;
use std::collections::{BTreeMap, BTreeSet};

use num::traits::Pow;
use num::{BigInt, BigRational, One, Zero};

use crate::limits::{Limit, Limits};

/// Variable letters with their exponents, sorted by letter. The empty monomial is the constant 1.
pub type Monomial = Vec<(u8, u64)>;

/// A polynomial. Terms with a zero coefficient are never stored, so equal polynomials compare equal.
#[derive(Debug, Clone, PartialEq, Eq, Default)]
pub struct Poly {
    terms: BTreeMap<Monomial, BigRational>,
}

/// Fails with [`Limit::NumberBits`] when the numerator or denominator is too long.
pub(crate) fn check_bits(value: &BigRational, limits: &Limits) -> Result<(), Limit> {
    if value.numer().bits() > limits.max_number_bits
        || value.denom().bits() > limits.max_number_bits
    {
        Err(Limit::NumberBits)
    } else {
        Ok(())
    }
}

fn add_term(
    terms: &mut BTreeMap<Monomial, BigRational>,
    monomial: Monomial,
    coefficient: BigRational,
) {
    match terms.entry(monomial) {
        Entry::Occupied(mut entry) => {
            *entry.get_mut() += coefficient;
            if entry.get().is_zero() {
                entry.remove();
            }
        }
        Entry::Vacant(entry) => {
            entry.insert(coefficient);
        }
    }
}

fn merge_monomials(a: &Monomial, b: &Monomial) -> Monomial {
    let mut merged = Monomial::with_capacity(a.len() + b.len());
    let (mut i, mut j) = (0, 0);
    while i < a.len() || j < b.len() {
        match (a.get(i), b.get(j)) {
            (Some(&(va, ea)), Some(&(vb, eb))) if va == vb => {
                merged.push((va, ea.saturating_add(eb)));
                i += 1;
                j += 1;
            }
            (Some(&(va, ea)), Some(&(vb, _))) if va < vb => {
                merged.push((va, ea));
                i += 1;
            }
            (_, Some(&(vb, eb))) => {
                merged.push((vb, eb));
                j += 1;
            }
            (Some(&(va, ea)), None) => {
                merged.push((va, ea));
                i += 1;
            }
            (None, None) => break,
        }
    }
    merged
}

/// Square-and-multiply with the bit limit checked on every intermediate. A base other than 0 and
/// ±1 only grows as it is raised, so an intermediate over the limit means the finished power is
/// over it too, and `2^1000000000` fails after a few squarings instead of being computed.
fn rational_pow(
    base: &BigRational,
    mut exponent: u64,
    limits: &Limits,
) -> Result<BigRational, Limit> {
    let mut result = BigRational::one();
    let mut square = base.clone();
    while exponent > 0 {
        if exponent & 1 == 1 {
            result *= &square;
            check_bits(&result, limits)?;
        }
        exponent >>= 1;
        if exponent > 0 {
            square = &square * &square;
            check_bits(&square, limits)?;
        }
    }
    Ok(result)
}

impl Poly {
    pub fn zero() -> Self {
        Self::default()
    }

    pub fn constant(value: BigRational) -> Self {
        let mut terms = BTreeMap::new();
        if !value.is_zero() {
            terms.insert(Monomial::new(), value);
        }
        Self { terms }
    }

    pub fn variable(letter: u8) -> Self {
        let mut terms = BTreeMap::new();
        terms.insert(vec![(letter, 1)], BigRational::one());
        Self { terms }
    }

    pub fn is_zero(&self) -> bool {
        self.terms.is_empty()
    }

    /// The value, when no variable appears. The zero polynomial is the constant 0.
    pub fn as_constant(&self) -> Option<BigRational> {
        match self.terms.len() {
            0 => Some(BigRational::zero()),
            1 => self.terms.get(&Monomial::new()).cloned(),
            _ => None,
        }
    }

    /// Total degree; 0 for constants.
    pub fn degree(&self) -> u64 {
        self.terms
            .keys()
            .map(|m| m.iter().fold(0u64, |sum, (_, e)| sum.saturating_add(*e)))
            .max()
            .unwrap_or(0)
    }

    /// Letters that occur in some term with a nonzero coefficient.
    pub fn variables(&self) -> BTreeSet<u8> {
        self.terms
            .keys()
            .flat_map(|m| m.iter().map(|&(letter, _)| letter))
            .collect()
    }

    pub fn coefficient(&self, monomial: &Monomial) -> BigRational {
        self.terms
            .get(monomial)
            .cloned()
            .unwrap_or_else(BigRational::zero)
    }

    /// Fails on the first of the terms, degree and number-size limits that the value exceeds.
    pub(crate) fn checked(self, limits: &Limits) -> Result<Self, Limit> {
        if self.is_zero() {
            // Zero is the number 0/1, whose denominator is one bit long.
            check_bits(&BigRational::zero(), limits)?;
        }
        if self.terms.len() > limits.max_terms {
            return Err(Limit::Terms);
        }
        if self.degree() > limits.max_degree {
            return Err(Limit::Degree);
        }
        for coefficient in self.terms.values() {
            check_bits(coefficient, limits)?;
        }
        Ok(self)
    }

    pub fn neg(&self) -> Self {
        Self {
            terms: self.terms.iter().map(|(m, c)| (m.clone(), -c)).collect(),
        }
    }

    pub fn add(&self, other: &Self) -> Self {
        let mut terms = self.terms.clone();
        for (monomial, coefficient) in &other.terms {
            add_term(&mut terms, monomial.clone(), coefficient.clone());
        }
        Self { terms }
    }

    pub fn sub(&self, other: &Self) -> Self {
        self.add(&other.neg())
    }

    /// Multiplies every coefficient by `factor`.
    pub fn scale(&self, factor: &BigRational) -> Self {
        if factor.is_zero() {
            return Self::zero();
        }
        Self {
            terms: self
                .terms
                .iter()
                .map(|(m, c)| (m.clone(), c * factor))
                .collect(),
        }
    }

    /// The product, with no limit applied: how big the work inside one multiplication gets is not
    /// part of the verdict, so only the finished value is checked by the callers.
    fn product(&self, other: &Self) -> Self {
        let mut terms = BTreeMap::new();
        for (ma, ca) in &self.terms {
            for (mb, cb) in &other.terms {
                add_term(&mut terms, merge_monomials(ma, mb), ca * cb);
            }
        }
        Self { terms }
    }

    pub fn mul(&self, other: &Self, limits: &Limits) -> Result<Self, Limit> {
        if self.is_zero() || other.is_zero() {
            return Self::zero().checked(limits);
        }
        // The degree of a product is the sum of the degrees, so refuse before doing the work.
        if self.degree().saturating_add(other.degree()) > limits.max_degree {
            return Err(Limit::Degree);
        }
        self.product(other).checked(limits)
    }

    pub fn pow(&self, mut exponent: u64, limits: &Limits) -> Result<Self, Limit> {
        if let Some(base) = self.as_constant() {
            return Self::constant(rational_pow(&base, exponent, limits)?).checked(limits);
        }
        if self.degree().saturating_mul(exponent) > limits.max_degree {
            return Err(Limit::Degree);
        }
        let mut result = Self::constant(BigRational::one());
        let mut square = self.clone();
        while exponent > 0 {
            if exponent & 1 == 1 {
                result = result.product(&square);
            }
            exponent >>= 1;
            if exponent > 0 {
                square = square.product(&square);
            }
        }
        result.checked(limits)
    }

    /// Substitutes exact values, with no limit. Returns `None` when a variable in the polynomial
    /// has no value.
    pub fn eval(&self, values: &BTreeMap<u8, BigRational>) -> Option<BigRational> {
        let mut total = BigRational::zero();
        for (monomial, coefficient) in &self.terms {
            let mut term = coefficient.clone();
            for &(letter, exponent) in monomial {
                term *= Pow::pow(values.get(&letter)?.clone(), exponent);
            }
            total += term;
        }
        Some(total)
    }

    /// The integer coefficients, or `None` if any coefficient is not an integer.
    pub fn integer_coefficients(&self) -> Option<Vec<BigInt>> {
        self.terms
            .values()
            .map(|c| c.is_integer().then(|| c.to_integer()))
            .collect()
    }
}
