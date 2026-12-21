/**
 * Runs a differential case file through the TypeScript implementation. vitest is the runner only
 * because the sources import each other with `.js` specifiers, which Node does not map to `.ts`.
 *
 *     DIFFERENTIAL_CASES=cases.json DIFFERENTIAL_OUT=results.json pnpm exec vitest run --root ../differential/typescript
 *
 * The result for each case has the shape of the shared vectors' `expected`. A documented caller
 * error becomes `{ caller_error: true }`. Any other exception becomes `{ crash: ... }`, which
 * compare.py always reports.
 */
import { readFileSync, writeFileSync } from "node:fs";
import { expect, test } from "vitest";
import { resolve, verify, type Target } from "../../typescript/src/grounding.js";
import {
  check,
  verifyClaim,
  type Limits,
  type Relation,
} from "../../typescript/src/mathVerify/index.js";
import {
  cohenKappa,
  compare,
  newcombeDifference,
  wilson,
  type Proportion,
} from "../../typescript/src/stats.js";
import {
  array,
  number,
  object,
  string,
  type Json,
  type JsonObject,
} from "../../typescript/test/json.js";

const RELATIONS: readonly Relation[] = ["value", "equivalent", "reduced", "factored", "solution"];

const LIMIT_KEYS: Record<string, keyof Limits> = {
  max_input_chars: "maxInputChars",
  max_depth: "maxDepth",
  max_exponent: "maxExponent",
  max_number_bits: "maxNumberBits",
  max_variables: "maxVariables",
  max_degree: "maxDegree",
  max_terms: "maxTerms",
};

/** A limit that is not a number cannot be passed to a typed API. The spec calls it a caller error. */
class NotRepresentable extends Error {}

function mathLimits(value: Json | undefined): Partial<Limits> {
  const limits: { -readonly [K in keyof Limits]?: number } = {};
  for (const [key, v] of Object.entries(object(value ?? {}, "limits"))) {
    const name = LIMIT_KEYS[key];
    if (name === undefined) throw new Error(`unknown limit ${key}`);
    if (typeof v !== "number") throw new NotRepresentable(key);
    limits[name] = v;
  }
  return limits;
}

function relationOf(value: Json | undefined): Relation {
  const name = string(value, "relation");
  const relation = RELATIONS.find((r) => r === name);
  if (relation === undefined) throw new Error(`unknown relation ${name}`);
  return relation;
}

function runMathVerify(op: string, i: JsonObject): Json {
  if (op === "check") {
    return {
      ...check(
        relationOf(i["relation"]),
        string(i["given"], "given"),
        string(i["option"], "option"),
        mathLimits(i["limits"]),
      ),
    };
  }
  const stem = i["stem"];
  return {
    ...verifyClaim({
      ...(stem === undefined ? {} : { stem: string(stem, "stem") }),
      relation: relationOf(i["relation"]),
      given: string(i["given"], "given"),
      options: array(i["options"], "options").map((o) => string(o, "option")),
      key: number(i["key"], "key"),
      limits: mathLimits(i["limits"]),
    }),
  };
}

function runGrounding(op: string, i: JsonObject): Json {
  const source = string(i["source"], "source");
  if (op === "verify") {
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

function proportion(value: Json | undefined): Proportion {
  const o = object(value, "proportion");
  return { passes: number(o["passes"], "passes"), runs: number(o["runs"], "runs") };
}

function runStats(op: string, i: JsonObject): Json {
  switch (op) {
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
    default: {
      const matrix = array(i["matrix"], "matrix").map((row) =>
        array(row, "row").map((n) => number(n, "count")),
      );
      const r = cohenKappa(matrix);
      return r.status === "undefined" ? { undefined: true } : { kappa: r.kappa };
    }
  }
}

function runCase(c: JsonObject): Json {
  const op = string(c["op"], "op");
  const input = object(c["input"], "input");
  try {
    switch (string(c["module"], "module")) {
      case "math_verify":
        return runMathVerify(op, input);
      case "grounding":
        return runGrounding(op, input);
      default:
        return runStats(op, input);
    }
  } catch (error) {
    // The module throws a RangeError for a limit out of range and for a key outside the options.
    // Other RangeErrors, such as a stack overflow or a BigInt that is too big, are crashes.
    const callerMistake =
      error instanceof RangeError &&
      /^(limit \w+ must be|key -?\d+ is not an index)/.test(error.message);
    if (error instanceof NotRepresentable || callerMistake) return { caller_error: true };
    const message = error instanceof Error ? `${error.name}: ${error.message}` : String(error);
    return { crash: message.slice(0, 200) };
  }
}

test("differential cases", () => {
  const casesPath = process.env["DIFFERENTIAL_CASES"];
  const outPath = process.env["DIFFERENTIAL_OUT"];
  if (casesPath === undefined || outPath === undefined) {
    throw new Error("set DIFFERENTIAL_CASES and DIFFERENTIAL_OUT");
  }
  const cases = array(JSON.parse(readFileSync(casesPath, "utf8")) as Json, "cases");
  const results: JsonObject = {};
  for (const raw of cases) {
    const c = object(raw, "case");
    results[string(c["id"], "id")] = runCase(c);
  }
  writeFileSync(outPath, JSON.stringify(results));
  expect(Object.keys(results).length).toBe(cases.length);
}, 600_000);
