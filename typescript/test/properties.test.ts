import * as fc from "fast-check";
import { describe, expect, test } from "vitest";
import { findMatches, resolve } from "../src/grounding.js";
import { check, verifyClaim, type Relation } from "../src/mathVerify/index.js";
import { cohenKappa, compare, wilson } from "../src/stats.js";

const RELATIONS: Relation[] = ["value", "equivalent", "reduced", "factored", "solution"];

const monomial = fc
  .tuple(
    fc.integer({ min: 1, max: 9 }),
    fc.constantFrom("x", "y", "z"),
    fc.integer({ min: 0, max: 3 }),
  )
  .map(([coefficient, name, exponent]) =>
    exponent === 0 ? `${coefficient}` : `${coefficient}${name}^${exponent}`,
  );

const sum = fc.array(monomial, { minLength: 1, maxLength: 4 });

describe("math_verify properties", () => {
  test("a sum of terms is equivalent to itself and to any reordering", () => {
    fc.assert(
      fc.property(sum, fc.nat(), (terms, shift) => {
        const given = terms.join(" + ");
        const turn = shift % terms.length;
        const reordered = [...terms.slice(turn), ...terms.slice(0, turn)].join(" + ");
        expect(check("equivalent", given, given)).toEqual({ status: "match" });
        expect(check("equivalent", given, reordered)).toEqual({ status: "match" });
      }),
    );
  });

  test("reading arbitrary short strings never throws", () => {
    const alphabet = fc.string({
      unit: fc.constantFrom(..."0123456789.xyz+-*/^() =±orand,"),
      maxLength: 40,
    });
    fc.assert(
      fc.property(fc.oneof(alphabet, fc.string({ maxLength: 40 })), alphabet, (a, b) => {
        for (const relation of RELATIONS) {
          expect(() => check(relation, a, b)).not.toThrow();
          expect(() => check(relation, b, a)).not.toThrow();
        }
        expect(() =>
          verifyClaim({ relation: "solution", given: a, options: [a, b], key: 0 }),
        ).not.toThrow();
      }),
      { numRuns: 500 },
    );
  });
});

describe("stats properties", () => {
  test("a Wilson interval lies in [0, 1] and contains the observed rate", () => {
    fc.assert(
      fc.property(fc.integer({ min: 1, max: 5000 }), fc.nat(), (trials, raw) => {
        const successes = raw % (trials + 1);
        const r = wilson(successes, trials);
        if (r.status !== "ok") throw new Error("expected a valid interval");
        const rate = successes / trials;
        expect(r.low).toBeGreaterThanOrEqual(0);
        expect(r.high).toBeLessThanOrEqual(1);
        expect(r.low).toBeLessThanOrEqual(rate + 1e-12);
        expect(r.high).toBeGreaterThanOrEqual(rate - 1e-12);
      }),
    );
  });

  test("identical sides are never better or worse", () => {
    fc.assert(
      fc.property(fc.integer({ min: 1, max: 200 }), fc.nat(), (runs, raw) => {
        const side = { passes: raw % (runs + 1), runs };
        expect(["no_difference", "too_few_runs"]).toContain(compare(side, side));
      }),
    );
  });

  test("kappa is not undefined for a table whose chance agreement is one only in floating point", () => {
    // pe is 1 - 1e-16 here, so a float test for pe = 1 says undefined where the exact one does not.
    const big = 20_000_000_000_000_000;
    expect(
      cohenKappa([
        [big, 0],
        [0, 1],
      ]),
    ).toEqual({ status: "ok", kappa: 1 });
  });
});

describe("caller errors", () => {
  test("a limit above its ceiling or not a non-negative integer is rejected", () => {
    expect(() => check("value", "1", "1", { maxInputChars: 4097 })).toThrow(RangeError);
    expect(() => check("value", "1", "1", { maxDepth: 101 })).toThrow(RangeError);
    expect(() => check("value", "1", "1", { maxTerms: -1 })).toThrow(RangeError);
    expect(() => check("value", "1", "1", { maxExponent: 1.5 })).toThrow(RangeError);
    expect(check("value", "1", "1", { maxInputChars: 4096, maxDepth: 100 })).toEqual({
      status: "match",
    });
  });

  test("verifyClaim rejects a bad limit even when the stem would skip the claim", () => {
    const claim = { relation: "value", given: "1", options: ["1"], key: 0 } as const;
    expect(() => verifyClaim({ ...claim, stem: "other", limits: { maxDepth: 101 } })).toThrow(
      RangeError,
    );
  });

  test("a source or a quote with an unpaired surrogate is rejected", () => {
    expect(() => findMatches("a\ud800b", "a")).toThrow(RangeError);
    expect(() => resolve("a\udc00", [])).toThrow(RangeError);
    expect(() => findMatches("ab", "a\ud800")).toThrow(RangeError);
    expect(() => resolve("ab", [{ quote: "a" }, { quote: "\udc00" }])).toThrow(RangeError);
  });

  // The result is what is asserted: a loop of a million multiplications would give the same answer.
  test("a huge exponent on a constant is refused without computing the power", () => {
    expect(check("value", "1", "2^1000000", { maxExponent: 1_000_000 })).toEqual({
      status: "skipped",
      reason: "limit:number_bits",
    });
    expect(check("value", "1", "1^1000000", { maxExponent: 1_000_000 })).toEqual({
      status: "match",
    });
  });
});

describe("grounding", () => {
  const unit = fc.constantFrom(..."abc 😀é-");

  test("a quote planted between delimiters is found at its code point offset", () => {
    fc.assert(
      fc.property(
        fc.string({ unit, maxLength: 10 }),
        fc.string({ unit, minLength: 1, maxLength: 12 }),
        fc.string({ unit, maxLength: 10 }),
        (before, raw, after) => {
          const quote = raw.trim();
          fc.pre(quote !== "");
          const start = Array.from(before).length + 1;
          expect(findMatches(`${before}|${quote}|${after}`, quote)).toContainEqual({
            start,
            end: start + Array.from(quote).length,
            slice: quote,
            matchedFolded: false,
          });
        },
      ),
    );
  });

  test("resolve gives each target one outcome and never overlaps two anchors", () => {
    const source = "the quick brown fox jumps over the lazy dog";
    const quote = fc.string({
      unit: fc.constantFrom(..."abcdefghijklmnopqrstuvwxyz "),
      maxLength: 12,
    });
    fc.assert(
      fc.property(fc.array(quote, { maxLength: 12 }), (quotes) => {
        const r = resolve(
          source,
          quotes.map((q) => ({ quote: q })),
        );
        const targets = [...r.anchors, ...r.dropped].map((o) => o.target).sort((a, b) => a - b);
        expect(targets).toEqual(quotes.map((_, i) => i));
        for (const [i, a] of r.anchors.entries())
          for (const b of r.anchors.slice(i + 1))
            expect(a.end <= b.start || b.end <= a.start).toBe(true);
      }),
    );
  });

  // The result is what is asserted. A quadratic search would also pass, only slowly, which a test
  // for time would make flaky.
  test("a quote that nearly matches at every offset of a long source gives the right result", () => {
    const source = "a".repeat(100_000);
    expect(findMatches(source, "a".repeat(50_000) + "b")).toEqual([]);
    expect(findMatches(source, "b" + "a".repeat(50_000))).toEqual([]);
    expect(findMatches(source, source)).toMatchObject([{ start: 0, end: 100_000 }]);
  });
});
