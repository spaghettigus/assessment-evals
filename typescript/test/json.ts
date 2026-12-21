/** Helpers for reading vector JSON without `any`. A missing or mistyped field is a bug in the vector or the adapter. */
export type Json = null | boolean | number | string | Json[] | { [key: string]: Json };

export type JsonObject = { [key: string]: Json };

export function object(value: Json | undefined, what: string): JsonObject {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    throw new Error(`${what} must be an object`);
  }
  return value;
}

export function array(value: Json | undefined, what: string): Json[] {
  if (!Array.isArray(value)) throw new Error(`${what} must be an array`);
  return value;
}

export function string(value: Json | undefined, what: string): string {
  if (typeof value !== "string") throw new Error(`${what} must be a string`);
  return value;
}

export function number(value: Json | undefined, what: string): number {
  if (typeof value !== "number") throw new Error(`${what} must be a number`);
  return value;
}

/** Floats within 1e-9, everything else exactly, and no extra or missing fields. */
export function diff(actual: Json, expected: Json, path = "$"): string[] {
  if (typeof actual === "number" && typeof expected === "number") {
    return Math.abs(actual - expected) <= 1e-9 ? [] : [`${path}: ${actual} != ${expected}`];
  }
  if (Array.isArray(actual) && Array.isArray(expected)) {
    const problems =
      actual.length === expected.length
        ? []
        : [`${path}: length ${actual.length} != ${expected.length}`];
    expected.forEach((e, i) => {
      problems.push(...diff(actual[i] ?? null, e, `${path}[${i}]`));
    });
    return problems;
  }
  if (
    typeof actual === "object" &&
    actual !== null &&
    !Array.isArray(actual) &&
    typeof expected === "object" &&
    expected !== null &&
    !Array.isArray(expected)
  ) {
    const problems: string[] = [];
    for (const key of new Set([...Object.keys(actual), ...Object.keys(expected)])) {
      const a = actual[key];
      const e = expected[key];
      if (a === undefined) problems.push(`${path}.${key}: missing from result`);
      else if (e === undefined) problems.push(`${path}.${key}: not in expected`);
      else problems.push(...diff(a, e, `${path}.${key}`));
    }
    return problems;
  }
  return actual === expected
    ? []
    : [`${path}: ${JSON.stringify(actual)} != ${JSON.stringify(expected)}`];
}
