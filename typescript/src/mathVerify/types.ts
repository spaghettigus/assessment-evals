/** Limits on untrusted input. Each default is the value named in spec/math_verify.md. */
export type Limits = {
  readonly maxInputChars: number;
  readonly maxDepth: number;
  readonly maxExponent: number;
  readonly maxNumberBits: number;
  readonly maxVariables: number;
  readonly maxDegree: number;
  readonly maxTerms: number;
};

export const DEFAULT_LIMITS: Limits = {
  maxInputChars: 256,
  maxDepth: 32,
  maxExponent: 32,
  maxNumberBits: 256,
  maxVariables: 3,
  maxDegree: 16,
  maxTerms: 128,
};

export type LimitReason =
  | "limit:input_chars"
  | "limit:depth"
  | "limit:exponent"
  | "limit:number_bits"
  | "limit:variables"
  | "limit:degree"
  | "limit:terms";

export type ReadReason =
  "unreadable" | "ambiguous_division" | "division_by_variable" | "division_by_zero" | LimitReason;

export type CheckReason =
  | ReadReason
  | "not_numeric"
  | "not_an_equation"
  | "incomplete_assignment"
  | "different_value"
  | "not_reduced"
  | "not_fully_factored"
  | "cannot_decide_factor";

export type Relation = "value" | "equivalent" | "reduced" | "factored" | "solution";

export type CheckResult =
  | { readonly status: "match" }
  | { readonly status: "no_match"; readonly reason: CheckReason }
  | { readonly status: "skipped"; readonly reason: CheckReason };

export type ClaimReason =
  | "given_not_in_stem"
  | "key_does_not_match"
  | "second_correct_option"
  | "key_skipped"
  | "option_skipped";

export type ClaimResult =
  | { readonly status: "verified" }
  | { readonly status: "rejected"; readonly reason: ClaimReason }
  | { readonly status: "skipped"; readonly reason: ClaimReason };

/** Thrown inside the module when a string cannot be read or a limit is hit. Never escapes `check`. */
export class Skip extends Error {
  constructor(readonly reason: CheckReason) {
    super(reason);
  }
}
