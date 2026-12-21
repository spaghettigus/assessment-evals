import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, test } from "vitest";
import { resolve, verify, type Target } from "../src/grounding.js";
import { check, verifyClaim, type Limits, type Relation } from "../src/mathVerify/index.js";
import { cohenKappa, compare, newcombeDifference, wilson, type Proportion } from "../src/stats.js";
import { array, diff, number, object, string, type Json, type JsonObject } from "./json.js";

type Case = { id: string; op: string; input: JsonObject; expected: JsonObject };

function load(name: string): Case[] {
  const path = fileURLToPath(new URL(`../../spec/test-vectors/${name}.json`, import.meta.url));
  const file = object(JSON.parse(readFileSync(path, "utf8")) as Json, name);
  return array(file["cases"], "cases").map((raw) => {
    const c = object(raw, "case");
    return {
      id: string(c["id"], "id"),
      op: string(c["op"], "op"),
      input: object(c["input"], "input"),
      expected: object(c["expected"], "expected"),
    };
  });
}

const RELATIONS: readonly Relation[] = ["value", "equivalent", "reduced", "factored", "solution"];

function relationOf(value: Json | undefined): Relation {
  const name = string(value, "relation");
  const relation = RELATIONS.find((r) => r === name);
  if (relation === undefined) throw new Error(`unknown relation ${name}`);
  return relation;
}

const LIMIT_KEYS: Record<string, keyof Limits> = {
  max_input_chars: "maxInputChars",
  max_depth: "maxDepth",
  max_exponent: "maxExponent",
  max_number_bits: "maxNumberBits",
  max_variables: "maxVariables",
  max_degree: "maxDegree",
  max_terms: "maxTerms",
};

function mathLimits(value: Json | undefined): Partial<Limits> {
  const limits: { -readonly [K in keyof Limits]?: number } = {};
  for (const [key, v] of Object.entries(object(value ?? {}, "limits"))) {
    const name = LIMIT_KEYS[key];
    if (name === undefined) throw new Error(`unknown limit ${key}`);
    limits[name] = number(v, key);
  }
  return limits;
}

function proportion(value: Json | undefined): Proportion {
  const o = object(value, "proportion");
  return { passes: number(o["passes"], "passes"), runs: number(o["runs"], "runs") };
}

function runMathVerify(c: Case): Json {
  const i = c.input;
  switch (c.op) {
    case "check": {
      const result = check(
        relationOf(i["relation"]),
        string(i["given"], "given"),
        string(i["option"], "option"),
        mathLimits(i["limits"]),
      );
      return { ...result };
    }
    case "verify_claim": {
      const stem = i["stem"];
      const result = verifyClaim({
        ...(stem === undefined ? {} : { stem: string(stem, "stem") }),
        relation: relationOf(i["relation"]),
        given: string(i["given"], "given"),
        options: array(i["options"], "options").map((o) => string(o, "option")),
        key: number(i["key"], "key"),
        limits: mathLimits(i["limits"]),
      });
      return { ...result };
    }
    default:
      throw new Error(`unknown op ${c.op}`);
  }
}

function runGrounding(c: Case): Json {
  const i = c.input;
  switch (c.op) {
    case "verify": {
      const source = string(i["source"], "source");
      const r = verify(source, string(i["quote"], "quote"));
      if (!r.found) return { found: false };
      return {
        found: true,
        start: r.start,
        end: r.end,
        slice: r.slice,
        matched_folded: r.matchedFolded,
        occurrences: r.occurrences,
      };
    }
    case "resolve": {
      const source = string(i["source"], "source");
      const targets: Target[] = array(i["targets"], "targets").map((raw) => {
        const t = object(raw, "target");
        const quote = string(t["quote"], "quote");
        return t["occurrence"] === undefined
          ? { quote }
          : { quote, occurrence: number(t["occurrence"], "occurrence") };
      });
      const limits = object(i["limits"] ?? {}, "limits");
      const r = resolve(source, targets, {
        ...(limits["max_words"] === undefined
          ? {}
          : { maxWords: number(limits["max_words"], "max_words") }),
        ...(limits["max_targets"] === undefined
          ? {}
          : { maxTargets: number(limits["max_targets"], "max_targets") }),
      });
      return {
        content_hash: r.contentHash,
        anchors: r.anchors.map((a) => ({
          target: a.target,
          start: a.start,
          end: a.end,
          slice: a.slice,
          matched_folded: a.matchedFolded,
        })),
        dropped: r.dropped.map((d) => ({ target: d.target, reason: d.reason })),
      };
    }
    default:
      throw new Error(`unknown op ${c.op}`);
  }
}

function runStats(c: Case): Json {
  const i = c.input;
  switch (c.op) {
    case "wilson": {
      const r = wilson(number(i["successes"], "successes"), number(i["trials"], "trials"));
      return r.status === "invalid" ? { invalid: true } : { low: r.low, high: r.high };
    }
    case "newcombe_difference": {
      const r = newcombeDifference(proportion(i["baseline"]), proportion(i["candidate"]));
      return r.status === "invalid"
        ? { invalid: true }
        : { difference: r.difference, low: r.low, high: r.high };
    }
    case "compare": {
      const minRuns = i["min_runs"];
      const options = minRuns === undefined ? {} : { minRuns: number(minRuns, "min_runs") };
      return { verdict: compare(proportion(i["baseline"]), proportion(i["candidate"]), options) };
    }
    case "cohen_kappa": {
      const matrix = array(i["matrix"], "matrix").map((row) =>
        array(row, "row").map((n) => number(n, "count")),
      );
      const r = cohenKappa(matrix);
      return r.status === "undefined" ? { undefined: true } : { kappa: r.kappa };
    }
    default:
      throw new Error(`unknown op ${c.op}`);
  }
}

const modules: [string, (c: Case) => Json][] = [
  ["math_verify", runMathVerify],
  ["grounding", runGrounding],
  ["stats", runStats],
];

for (const [name, run] of modules) {
  describe(`vectors: ${name}`, () => {
    const cases = load(name);
    test("file has cases with unique ids", () => {
      expect(cases.length).toBeGreaterThan(0);
      expect(new Set(cases.map((c) => c.id)).size).toBe(cases.length);
    });
    test.each(cases.map((c) => [c.id, c] as const))("%s", (_id, c) => {
      expect(diff(run(c), c.expected)).toEqual([]);
    });
  });
}

test("an unknown op fails instead of being skipped", () => {
  const fake: Case = { id: "x", op: "no_such_op", input: {}, expected: {} };
  for (const [, run] of modules) expect(() => run(fake)).toThrow(/unknown op/);
});
