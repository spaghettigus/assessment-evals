import { constantValue, degree, isConstant, variablesOf, type Polynomial } from "./polynomial.js";
import { evaluate, type Node } from "./parser.js";
import { gcd, isInteger, isPerfectSquare, type Rational } from "./rational.js";
import type { Arithmetic } from "./polynomial.js";

export type FactorClass = "irreducible" | "reducible" | "undecided";

/**
 * Classifies one factor's base polynomial by the rules in spec/math_verify.md. Only what can be
 * decided exactly is decided: content, linear factors and quadratics in one variable.
 */
export function classify(base: Polynomial): FactorClass {
  if (isConstant(base)) return "undecided";
  const coefficients = [...base.values()].map((t) => t.coefficient);
  if (!coefficients.every(isInteger)) return "undecided";

  const content = coefficients.reduce((g, c) => gcd(g, c.n), 0n);
  if (content > 1n) return "reducible";

  const total = degree(base);
  if (total === 1) return "irreducible";

  const names = variablesOf(base);
  const [name] = names;
  if (total === 2 && names.length === 1 && name !== undefined) {
    const at = (key: string): Rational | undefined => base.get(key)?.coefficient;
    const a = at(`${name}2`)?.n ?? 0n;
    const b = at(`${name}1`)?.n ?? 0n;
    const c = constantValue(base).n;
    return isPerfectSquare(b * b - 4n * a * c) ? "reducible" : "irreducible";
  }
  return "undecided";
}

/** A sign belongs to the value, which is compared separately, so it is not part of a factor. */
function withoutSign(node: Node): Node {
  return node.kind === "negate" ? withoutSign(node.operand) : node;
}

/**
 * The operands of a product, with nested products flattened. A product that contains a division has
 * no factor list and is one `undefined` operand, which cannot be decided.
 */
function operands(node: Node): (Node | undefined)[] {
  const bare = withoutSign(node);
  if (bare.kind !== "product") return [bare];
  if (bare.factors.some((f) => f.divide)) return [undefined];
  return bare.factors.flatMap((f) => operands(f.node));
}

/**
 * What an operand contributes. A power contributes its base, read by the same rules: the operands of
 * a base that is a product, and the base of a base that is a power.
 */
function expand(operand: Node | undefined): (Node | undefined)[] {
  return operand?.kind === "power" ? operands(operand.base).flatMap(expand) : [operand];
}

/**
 * Classifies each factor of the option as the spec's five rules list them. A leading number literal
 * is the constant and is set aside, and a power contributes its base.
 */
export function classifyFactors(option: Node, arithmetic: Arithmetic): FactorClass[] {
  const [first, ...rest] = operands(option);
  const factors = first?.kind === "number" ? rest : [first, ...rest];
  return factors
    .flatMap(expand)
    .map((factor) => (factor === undefined ? "undecided" : classify(evaluate(factor, arithmetic))));
}
