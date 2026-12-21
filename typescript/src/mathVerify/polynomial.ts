import {
  ONE,
  ZERO,
  add,
  bitLength,
  equals,
  isZero,
  mul,
  neg,
  reciprocal,
  type Rational,
} from "./rational.js";
import { Skip, type Limits } from "./types.js";

/** Variable name to exponent, listing only exponents above zero. */
export type Exponents = Readonly<Record<string, number>>;

export type Term = { readonly exponents: Exponents; readonly coefficient: Rational };

/** A polynomial in lowercase variables with exact coefficients, keyed by monomial. */
export type Polynomial = ReadonlyMap<string, Term>;

function monomialKey(exponents: Exponents): string {
  return Object.keys(exponents)
    .sort()
    .map((name) => `${name}${exponents[name]}`)
    .join("");
}

export function constant(value: Rational): Polynomial {
  return isZero(value) ? new Map() : new Map([["", { exponents: {}, coefficient: value }]]);
}

export function variable(name: string): Polynomial {
  const exponents = { [name]: 1 };
  return new Map([[monomialKey(exponents), { exponents, coefficient: ONE }]]);
}

export function totalDegree(term: Term): number {
  return Object.values(term.exponents).reduce((sum, e) => sum + e, 0);
}

export function degree(p: Polynomial): number {
  let highest = 0;
  for (const term of p.values()) highest = Math.max(highest, totalDegree(term));
  return highest;
}

export function variablesOf(p: Polynomial): string[] {
  const names = new Set<string>();
  for (const term of p.values()) for (const name of Object.keys(term.exponents)) names.add(name);
  return [...names].sort();
}

export const isConstant = (p: Polynomial): boolean => p.size === 0 || (p.size === 1 && p.has(""));

/** The value of a polynomial with no variables. */
export function constantValue(p: Polynomial): Rational {
  return p.get("")?.coefficient ?? ZERO;
}

export function samePolynomial(a: Polynomial, b: Polynomial): boolean {
  if (a.size !== b.size) return false;
  for (const [key, term] of a) {
    const other = b.get(key);
    if (other === undefined || !equals(term.coefficient, other.coefficient)) return false;
  }
  return true;
}

/**
 * Arithmetic with the three value limits of spec/math_verify.md. Each operation checks its finished
 * result and nothing inside it, so a verdict does not depend on how a product is computed.
 */
export class Arithmetic {
  constructor(private readonly limits: Limits) {}

  private within(p: Polynomial): Polynomial {
    const { maxNumberBits, maxDegree, maxTerms } = this.limits;
    if (degree(p) > maxDegree) throw new Skip("limit:degree");
    if (p.size > maxTerms) throw new Skip("limit:terms");
    // Zero has no terms and is the number 0/1, whose denominator is one bit long.
    const coefficients = p.size === 0 ? [ZERO] : [...p.values()].map((t) => t.coefficient);
    for (const coefficient of coefficients) {
      if (bitLength(coefficient.n) > maxNumberBits || bitLength(coefficient.d) > maxNumberBits)
        throw new Skip("limit:number_bits");
    }
    return p;
  }

  number(value: Rational): Polynomial {
    return this.within(constant(value));
  }

  variable(name: string): Polynomial {
    return this.within(variable(name));
  }

  add(a: Polynomial, b: Polynomial): Polynomial {
    const sum = new Map(a);
    for (const [key, term] of b) {
      const existing = sum.get(key);
      const coefficient =
        existing === undefined ? term.coefficient : add(existing.coefficient, term.coefficient);
      if (isZero(coefficient)) sum.delete(key);
      else sum.set(key, { exponents: term.exponents, coefficient });
    }
    return this.within(sum);
  }

  negate(p: Polynomial): Polynomial {
    return new Map([...p].map(([key, t]) => [key, { ...t, coefficient: neg(t.coefficient) }]));
  }

  subtract(a: Polynomial, b: Polynomial): Polynomial {
    return this.add(a, this.negate(b));
  }

  multiply(a: Polynomial, b: Polynomial): Polynomial {
    return this.within(times(a, b));
  }

  /** The caller has checked the exponent against `maxExponent`. */
  power(base: Polynomial, exponent: number): Polynomial {
    if (degree(base) * exponent > this.limits.maxDegree) throw new Skip("limit:degree");
    if (this.constantTooLarge(base, exponent)) throw new Skip("limit:number_bits");
    let result = constant(ONE);
    let square = base;
    for (let left = exponent; left > 0; left = Math.floor(left / 2)) {
      if (left % 2 === 1) result = times(result, square);
      if (left > 1) square = times(square, square);
    }
    return this.within(result);
  }

  /**
   * A constant only grows when it is raised, so a result that cannot fit is refused before it is
   * computed: `n^e` has at least `(bits(n) - 1) * e + 1` bits.
   */
  private constantTooLarge(base: Polynomial, exponent: number): boolean {
    if (!isConstant(base) || isZero(constantValue(base))) return false;
    const { n, d } = constantValue(base);
    const bits = Math.max(bitLength(n), bitLength(d));
    return (bits - 1) * exponent + 1 > this.limits.maxNumberBits;
  }

  /** Divides by a constant polynomial; anything else is not something the module can do exactly. */
  divide(numerator: Polynomial, divisor: Polynomial): Polynomial {
    if (!isConstant(divisor)) throw new Skip("division_by_variable");
    const value = constantValue(divisor);
    if (isZero(value)) throw new Skip("division_by_zero");
    return this.multiply(numerator, constant(reciprocal(value)));
  }
}

/** The exact product, with no limit applied. */
export function times(a: Polynomial, b: Polynomial): Polynomial {
  const product = new Map<string, Term>();
  for (const x of a.values()) {
    for (const y of b.values()) {
      const exponents: Record<string, number> = { ...x.exponents };
      for (const [name, e] of Object.entries(y.exponents))
        exponents[name] = (exponents[name] ?? 0) + e;
      const key = monomialKey(exponents);
      const existing = product.get(key);
      const coefficient = mul(x.coefficient, y.coefficient);
      const total = existing === undefined ? coefficient : add(existing.coefficient, coefficient);
      if (isZero(total)) product.delete(key);
      else product.set(key, { exponents, coefficient: total });
    }
  }
  return product;
}
