import type { Arithmetic, Polynomial } from "./polynomial.js";
import { constant } from "./polynomial.js";
import { ONE, rational, type Rational } from "./rational.js";
import { Skip, type Limits } from "./types.js";

/**
 * Parentheses only group, so the tree has no node for them. A sum, a product and a run of signs are
 * each one flat node, because only parentheses may nest.
 */
export type Node =
  | { readonly kind: "number"; readonly value: Rational }
  | { readonly kind: "variable"; readonly name: string }
  | { readonly kind: "negate"; readonly operand: Node }
  | { readonly kind: "power"; readonly base: Node; readonly exponent: number }
  | { readonly kind: "sum"; readonly terms: readonly { subtract: boolean; node: Node }[] }
  | { readonly kind: "product"; readonly factors: readonly { divide: boolean; node: Node }[] };

type Token =
  | { readonly kind: "number"; readonly digits: string; readonly fraction: string | undefined }
  | { readonly kind: "variable"; readonly name: string }
  | { readonly kind: "symbol"; readonly symbol: string };

const SYMBOLS = new Set(["+", "-", "*", "/", "^", "(", ")"]);

const isDigit = (c: string | undefined): c is string => c !== undefined && c >= "0" && c <= "9";
const isLetter = (c: string | undefined): c is string => c !== undefined && c >= "a" && c <= "z";

/** The lowercase ASCII letters that occur in `text`, which is how `given` sets the alphabet. */
export function lettersIn(text: string): Set<string> {
  return new Set(Array.from(text).filter(isLetter));
}

function tokenize(chars: readonly string[]): Token[] {
  const tokens: Token[] = [];
  let i = 0;
  while (i < chars.length) {
    const c = chars[i] as string;
    if (c === " ") {
      i++;
    } else if (isDigit(c)) {
      let digits = "";
      while (isDigit(chars[i])) digits += chars[i++];
      let fraction: string | undefined;
      if (chars[i] === ".") {
        i++;
        fraction = "";
        while (isDigit(chars[i])) fraction += chars[i++];
        if (fraction === "") throw new Skip("unreadable");
      }
      tokens.push({ kind: "number", digits, fraction });
    } else if (isLetter(c)) {
      tokens.push({ kind: "variable", name: c });
      i++;
    } else if (SYMBOLS.has(c)) {
      tokens.push({ kind: "symbol", symbol: c });
      i++;
    } else {
      throw new Skip("unreadable");
    }
  }
  return tokens;
}

class Parser {
  private position = 0;
  private depth = 0;

  constructor(
    private readonly tokens: readonly Token[],
    private readonly limits: Limits,
  ) {}

  parse(): Node {
    const node = this.expression();
    if (this.position < this.tokens.length) throw new Skip("unreadable");
    return node;
  }

  private peek(): Token | undefined {
    return this.tokens[this.position];
  }

  private peekSymbol(): string | undefined {
    const token = this.peek();
    return token?.kind === "symbol" ? token.symbol : undefined;
  }

  /** A variable or an opening parenthesis can follow a factor directly, which multiplies. */
  private startsJuxtaposedFactor(): boolean {
    const token = this.peek();
    return token?.kind === "variable" || (token?.kind === "symbol" && token.symbol === "(");
  }

  private expression(): Node {
    const terms = [{ subtract: false, node: this.term() }];
    for (
      let symbol = this.peekSymbol();
      symbol === "+" || symbol === "-";
      symbol = this.peekSymbol()
    ) {
      this.position++;
      terms.push({ subtract: symbol === "-", node: this.term() });
    }
    const [only] = terms;
    return terms.length === 1 && only !== undefined ? only.node : { kind: "sum", terms };
  }

  private term(): Node {
    const factors = [{ divide: false, node: this.unary() }];
    for (;;) {
      const symbol = this.peekSymbol();
      if (symbol === "*") {
        this.position++;
        factors.push({ divide: false, node: this.unary() });
      } else if (symbol === "/") {
        this.position++;
        factors.push({ divide: true, node: this.unary() });
        if (this.startsJuxtaposedFactor()) throw new Skip("ambiguous_division");
      } else if (this.startsJuxtaposedFactor()) {
        factors.push({ divide: false, node: this.unary() });
      } else {
        const [only] = factors;
        return factors.length === 1 && only !== undefined
          ? only.node
          : { kind: "product", factors };
      }
    }
  }

  /** A run of signs is one flag, so its length costs no stack. */
  private unary(): Node {
    let negative = false;
    for (
      let symbol = this.peekSymbol();
      symbol === "-" || symbol === "+";
      symbol = this.peekSymbol()
    ) {
      negative = negative !== (symbol === "-");
      this.position++;
    }
    const node = this.power();
    return negative ? { kind: "negate", operand: node } : node;
  }

  private power(): Node {
    const base = this.atom();
    if (this.peekSymbol() !== "^") return base;
    this.position++;
    const token = this.peek();
    if (token?.kind !== "number" || token.fraction !== undefined) throw new Skip("unreadable");
    this.position++;
    if (BigInt(token.digits) > BigInt(this.limits.maxExponent)) throw new Skip("limit:exponent");
    return { kind: "power", base, exponent: Number(token.digits) };
  }

  private atom(): Node {
    const token = this.peek();
    if (token === undefined) throw new Skip("unreadable");
    this.position++;

    if (token.kind === "number") {
      const fraction = token.fraction ?? "";
      return {
        kind: "number",
        value: rational(BigInt(token.digits + fraction), 10n ** BigInt(fraction.length)),
      };
    }
    if (token.kind === "variable") return { kind: "variable", name: token.name };

    if (token.symbol !== "(") throw new Skip("unreadable");
    if (++this.depth > this.limits.maxDepth) throw new Skip("limit:depth");
    const inner = this.expression();
    if (this.peekSymbol() !== ")") throw new Skip("unreadable");
    this.position++;
    this.depth--;
    return inner;
  }
}

/**
 * Reads an expression into a tree. Throws `Skip` for a string the module cannot read. The caller has
 * already applied the length, character and letter steps, and number size is checked when the tree is
 * evaluated, so a parsing fault always wins over it.
 */
export function parse(text: string, limits: Limits): Node {
  return new Parser(tokenize(Array.from(text)), limits).parse();
}

export function evaluate(node: Node, arithmetic: Arithmetic): Polynomial {
  switch (node.kind) {
    case "number":
      return arithmetic.number(node.value);
    case "variable":
      return arithmetic.variable(node.name);
    case "negate":
      return arithmetic.negate(evaluate(node.operand, arithmetic));
    case "power":
      return arithmetic.power(evaluate(node.base, arithmetic), node.exponent);
    case "sum": {
      let total: Polynomial = new Map();
      for (const { subtract, node: term } of node.terms) {
        const value = evaluate(term, arithmetic);
        total = subtract ? arithmetic.subtract(total, value) : arithmetic.add(total, value);
      }
      return total;
    }
    case "product": {
      let total = constant(ONE);
      for (const { divide, node: factor } of node.factors) {
        const value = evaluate(factor, arithmetic);
        total = divide ? arithmetic.divide(total, value) : arithmetic.multiply(total, value);
      }
      return total;
    }
  }
}
