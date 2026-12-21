/**
 * Checks the answer key of a computed multiple-choice question with exact arithmetic.
 * See spec/math_verify.md.
 */
import { classifyFactors } from "./factoring.js";
import { evaluate, lettersIn, parse, type Node } from "./parser.js";
import {
  Arithmetic,
  constantValue,
  isConstant,
  samePolynomial,
  variablesOf,
  type Polynomial,
} from "./polynomial.js";
import { ZERO, add, equals, gcd, isZero, mul, neg, type Rational } from "./rational.js";
import {
  DEFAULT_LIMITS,
  Skip,
  type CheckReason,
  type CheckResult,
  type ClaimResult,
  type Limits,
  type Relation,
} from "./types.js";

export {
  DEFAULT_LIMITS,
  type CheckReason,
  type CheckResult,
  type ClaimReason,
  type ClaimResult,
} from "./types.js";
export type { Limits, Relation } from "./types.js";

export type Claim = {
  readonly stem?: string;
  readonly relation: Relation;
  readonly given: string;
  readonly options: readonly string[];
  /** Index into `options` of the option marked correct. */
  readonly key: number;
  readonly limits?: Partial<Limits>;
};

type Outcome = { readonly result: CheckResult; readonly solutions?: number };

const match = (solutions?: number): Outcome =>
  solutions === undefined
    ? { result: { status: "match" } }
    : { result: { status: "match" }, solutions };
const noMatch = (reason: CheckReason): Outcome => ({ result: { status: "no_match", reason } });

class Checker {
  private readonly arithmetic: Arithmetic;

  constructor(private readonly limits: Limits) {
    this.arithmetic = new Arithmetic(limits);
  }

  /**
   * Steps 1 to 3 of the reading order: length, characters and letters. `given` has no alphabet and
   * is counted against `max_variables`; an option is held to the alphabet of `given`.
   */
  private screen(text: string, alphabet?: ReadonlySet<string>): void {
    const chars = Array.from(text);
    if (chars.length > this.limits.maxInputChars) throw new Skip("limit:input_chars");
    if (!chars.every((c) => ALLOWED_CHARACTER.test(c))) throw new Skip("unreadable");
    if (alphabet === undefined) {
      if (lettersIn(text).size > this.limits.maxVariables) throw new Skip("limit:variables");
    } else if (chars.some((c) => isLowercase(c) && !alphabet.has(c))) {
      throw new Skip("unreadable");
    }
  }

  /** The whole reading order for one string. */
  private read(text: string, alphabet?: ReadonlySet<string>): { node: Node; poly: Polynomial } {
    this.screen(text, alphabet);
    const node = parse(text, this.limits);
    return { node, poly: evaluate(node, this.arithmetic) };
  }

  run(relation: Relation, given: string, option: string): Outcome {
    if (relation === "solution") return this.solution(given, option);

    const g = this.read(given);
    const o = this.read(option, lettersIn(given));

    switch (relation) {
      case "value":
      case "reduced": {
        if (!isConstant(g.poly) || !isConstant(o.poly)) throw new Skip("not_numeric");
        if (!equals(constantValue(g.poly), constantValue(o.poly)))
          return noMatch("different_value");
        return relation === "value" || isLowestTerms(option) ? match() : noMatch("not_reduced");
      }
      case "equivalent":
        return samePolynomial(g.poly, o.poly) ? match() : noMatch("different_value");
      case "factored": {
        if (!samePolynomial(g.poly, o.poly)) return noMatch("different_value");
        const classes = classifyFactors(o.node, this.arithmetic);
        if (classes.includes("reducible")) return noMatch("not_fully_factored");
        if (classes.includes("undecided")) throw new Skip("cannot_decide_factor");
        return match();
      }
    }
  }

  private solution(given: string, option: string): Outcome {
    this.screen(given.replaceAll("=", " "));
    const sides = given.split("=");
    const [left, right] = sides;
    if (sides.length !== 2 || left === undefined || right === undefined)
      throw new Skip("not_an_equation");

    // Both sides are parsed before either is evaluated, because a parsing fault outranks an evaluation one.
    const leftNode = parse(left, this.limits);
    const rightNode = parse(right, this.limits);
    const difference = this.arithmetic.subtract(
      evaluate(leftNode, this.arithmetic),
      evaluate(rightNode, this.arithmetic),
    );
    const names = variablesOf(difference);

    // Step 1: separators and the sign are blanked before the character and letter steps.
    // Each is blanked to its own width, so the length checked is the option's length as written.
    const blank = (found: string): string => " ".repeat(found.length);
    this.screen(option.replaceAll(WORD_SEPARATORS, blank).replace(/[=,±]/g, " "), lettersIn(given));
    const alternatives = option
      .split(WORD_OR)
      .map((alternative) => alternative.split(WORD_AND_OR_COMMA).map(readAssignment));
    const values = alternatives.map((alternative) =>
      alternative.map((assignment) => this.value(assignment)),
    );

    const candidates = new Map<string, ReadonlyMap<string, Rational>>();
    for (const alternative of values) {
      for (const assignment of expand(bind(alternative, names))) {
        const key = [...assignment]
          .map(([n, v]) => `${n}=${v.n}/${v.d}`)
          .sort()
          .join(",");
        candidates.set(key, assignment);
      }
    }

    for (const assignment of candidates.values()) {
      if (!isZero(substitute(difference, assignment))) return noMatch("different_value");
    }
    return match(candidates.size);
  }

  /** Step 3: a value is parsed and evaluated, and must be a number. */
  private value({ name, signed, value }: Assignment): Valued {
    const poly = evaluate(parse(value, this.limits), this.arithmetic);
    if (!isConstant(poly)) throw new Skip("not_numeric");
    return { name, signed, value: constantValue(poly) };
  }
}

type Assignment = { name: string | undefined; signed: boolean; value: string };
type Valued = { name: string | undefined; signed: boolean; value: Rational };

/** Step 2: `x = ±3`, `x = 3` or a bare `3`, with every side present. */
function readAssignment(piece: string): Assignment {
  const parts = piece.split("=").map((part) => part.trim());
  if (parts.length > 2) throw new Skip("unreadable");
  const written = parts.at(-1) ?? "";
  const signed = written.startsWith("±");
  const value = signed ? written.slice(1).trim() : written;
  const name = parts.length === 2 ? parts[0] : undefined;
  if (value === "" || (name !== undefined && !/^[a-z]$/.test(name))) throw new Skip("unreadable");
  return { name, signed, value };
}

/**
 * Step 4: every variable of the equation exactly once and no other. A bare value stands for the
 * equation's variable when it has exactly one.
 */
function bind(
  alternative: readonly Valued[],
  names: readonly string[],
): Map<string, readonly Rational[]> {
  const assigned = new Map<string, readonly Rational[]>();
  for (const { name, signed, value } of alternative) {
    const target = name ?? (names.length === 1 ? names[0] : undefined);
    if (target === undefined || assigned.has(target)) throw new Skip("incomplete_assignment");
    assigned.set(target, signed ? [value, neg(value)] : [value]);
  }
  if (assigned.size !== names.length || !names.every((n) => assigned.has(n)))
    throw new Skip("incomplete_assignment");
  return assigned;
}

/** Turns each `±` into two alternatives. */
function expand(assigned: ReadonlyMap<string, readonly Rational[]>): Map<string, Rational>[] {
  let alternatives: Map<string, Rational>[] = [new Map()];
  for (const [name, values] of assigned) {
    alternatives = alternatives.flatMap((partial) =>
      values.map((value) => new Map(partial).set(name, value)),
    );
  }
  return alternatives;
}

/** Exact, with no limit: the limits on the equation and on each value already bound the work. */
function substitute(p: Polynomial, values: ReadonlyMap<string, Rational>): Rational {
  let total = ZERO;
  for (const term of p.values()) {
    let product = term.coefficient;
    for (const [name, exponent] of Object.entries(term.exponents)) {
      for (let i = 0; i < exponent; i++) product = mul(product, values.get(name) ?? ZERO);
    }
    total = add(total, product);
  }
  return total;
}

const ALLOWED_CHARACTER = /^[0-9a-z +\-*/^().]$/;
const isLowercase = (c: string): boolean => c >= "a" && c <= "z";
const WORD_SEPARATORS = /(?<![a-z])(?:or|and)(?![a-z])/g;
const WORD_OR = /(?<![a-z])or(?![a-z])/;
const WORD_AND_OR_COMMA = /,|(?<![a-z])and(?![a-z])/;

/** Whether the written form is `-?digits` or `-?digits/digits` with a denominator above 1 and no common factor. */
function isLowestTerms(option: string): boolean {
  const text = option.replaceAll(" ", "");
  if (/^-?\d+$/.test(text)) return true;
  const fraction = /^(-?\d+)\/(\d+)$/.exec(text);
  if (fraction === null) return false;
  const denominator = BigInt(fraction[2] as string);
  return denominator > 1n && gcd(BigInt(fraction[1] as string), denominator) === 1n;
}

const LIMIT_CEILINGS: Partial<Record<keyof Limits, number>> = {
  maxInputChars: 4096,
  maxDepth: 100,
};

/** A limit outside its range is a mistake by the caller, like an out-of-range `key`. */
function resolveLimits(limits: Partial<Limits> | undefined): Limits {
  const resolved = { ...DEFAULT_LIMITS, ...limits };
  for (const [name, value] of Object.entries(resolved)) {
    const ceiling = LIMIT_CEILINGS[name as keyof Limits] ?? Infinity;
    if (!Number.isInteger(value) || value < 0 || value > ceiling) {
      throw new RangeError(`limit ${name} must be an integer from 0 to ${ceiling}, not ${value}`);
    }
  }
  return resolved;
}

function checkWithCount(
  relation: Relation,
  given: string,
  option: string,
  limits: Limits,
): Outcome {
  try {
    return new Checker(limits).run(relation, given, option);
  } catch (error) {
    if (error instanceof Skip) return { result: { status: "skipped", reason: error.reason } };
    throw error;
  }
}

/** Whether `option` satisfies `relation` against `given`. Unreadable input is skipped, never wrong. */
export function check(
  relation: Relation,
  given: string,
  option: string,
  limits?: Partial<Limits>,
): CheckResult {
  return checkWithCount(relation, given, option, resolveLimits(limits)).result;
}

/** Whether the key is right and no other option is also right. */
export function verifyClaim(claim: Claim): ClaimResult {
  const { stem, relation, given, options, key } = claim;
  if (!Number.isInteger(key) || key < 0 || key >= options.length) {
    throw new RangeError(`key ${key} is not an index into ${options.length} options`);
  }
  const limits = resolveLimits(claim.limits);

  if (stem !== undefined && !stripWhitespace(stem).includes(stripWhitespace(given))) {
    return { status: "skipped", reason: "given_not_in_stem" };
  }

  const outcomes = options.map((option) => checkWithCount(relation, given, option, limits));
  const keyOutcome = outcomes[key] as Outcome;
  if (keyOutcome.result.status === "no_match")
    return { status: "rejected", reason: "key_does_not_match" };

  for (const [index, outcome] of outcomes.entries()) {
    if (index === key || outcome.result.status !== "match") continue;
    // An answer that names fewer solutions than the key is incomplete, not a second correct one.
    const incomplete =
      relation === "solution" &&
      keyOutcome.solutions !== undefined &&
      (outcome.solutions ?? 0) < keyOutcome.solutions;
    if (!incomplete) return { status: "rejected", reason: "second_correct_option" };
  }

  if (keyOutcome.result.status === "skipped") return { status: "skipped", reason: "key_skipped" };
  if (outcomes.some((o) => o.result.status === "skipped")) {
    return { status: "skipped", reason: "option_skipped" };
  }
  return { status: "verified" };
}

/** The code points the spec lists, and no others: `\s` would also strip U+FEFF and U+2028. */
function stripWhitespace(text: string): string {
  return text.replace(/[\t\n\r \u00a0\u2002-\u200a\u202f\u3000]/g, "");
}
