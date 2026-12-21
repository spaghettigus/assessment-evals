/**
 * Checks that a quotation is in a source text and resolves it to an exact span.
 * See spec/grounding.md. All offsets are code point indices, with `end` exclusive.
 */
import { createHash } from "node:crypto";

export type Match = {
  readonly start: number;
  readonly end: number;
  readonly slice: string;
  readonly matchedFolded: boolean;
};

export type VerifyResult =
  ({ readonly found: true; readonly occurrences: number } & Match) | { readonly found: false };

export type Target = { readonly quote: string; readonly occurrence?: number };

export type ResolveLimits = { readonly maxWords?: number; readonly maxTargets?: number };

export type DropReason =
  | "over_target_limit"
  | "empty_quote"
  | "not_found"
  | "bad_occurrence"
  | "ambiguous"
  | "crosses_paragraph"
  | "no_words"
  | "too_many_words"
  | "overlaps_earlier";

export type Anchor = Match & { readonly target: number };

export type Resolution = {
  readonly contentHash: string;
  readonly anchors: readonly Anchor[];
  readonly dropped: readonly { readonly target: number; readonly reason: DropReason }[];
};

const DEFAULT_MAX_WORDS = 12;
const DEFAULT_MAX_TARGETS = 8;

const DELETED = new Set([0x200b, 0x200c, 0x200d, 0x2060, 0xfeff, 0x00ad]);
const SINGLE_QUOTES = new Set([0x2018, 0x2019, 0x201a, 0x2032]);
const DOUBLE_QUOTES = new Set([0x201c, 0x201d, 0x201e, 0x2033, 0x00ab, 0x00bb]);
const DASHES = new Set([0x2010, 0x2011, 0x2012, 0x2013, 0x2014, 0x2212]);
const ELLIPSIS = 0x2026;

function isWhitespace(point: string): boolean {
  const code = point.codePointAt(0) ?? -1;
  return (
    code === 0x09 ||
    code === 0x0a ||
    code === 0x0d ||
    code === 0x20 ||
    code === 0xa0 ||
    (code >= 0x2002 && code <= 0x200a) ||
    code === 0x202f ||
    code === 0x3000
  );
}

const WORD_CHARACTER = /^[\p{L}\p{M}\p{N}]$/u;

function isWordCharacter(point: string | undefined): boolean {
  return point !== undefined && WORD_CHARACTER.test(point);
}

/** Folded text where every character remembers the original code points it came from. */
type Folded = {
  readonly points: string[];
  readonly starts: number[];
  readonly ends: number[];
};

function fold(source: readonly string[]): Folded {
  const folded: Folded = { points: [], starts: [], ends: [] };
  const push = (point: string, start: number, end: number): void => {
    folded.points.push(point);
    folded.starts.push(start);
    folded.ends.push(end);
  };

  let i = 0;
  while (i < source.length) {
    const point = source[i] as string;
    const code = point.codePointAt(0) as number;

    if (isWhitespace(point)) {
      // Deleted characters between two whitespace characters belong to the run; any after the
      // last whitespace character do not.
      let last = i;
      for (let j = i + 1; j < source.length; j++) {
        const next = source[j] as string;
        if (isWhitespace(next)) last = j;
        else if (!DELETED.has(next.codePointAt(0) as number)) break;
      }
      push(" ", i, last + 1);
      i = last + 1;
      continue;
    }

    if (DELETED.has(code)) {
      // Dropped without a trace.
    } else if (SINGLE_QUOTES.has(code)) push("'", i, i + 1);
    else if (DOUBLE_QUOTES.has(code)) push('"', i, i + 1);
    else if (DASHES.has(code)) push("-", i, i + 1);
    else if (code === ELLIPSIS) for (let k = 0; k < 3; k++) push(".", i, i + 1);
    else push(point, i, i + 1);
    i++;
  }
  return folded;
}

function trimWhitespace(points: readonly string[]): string[] {
  let start = 0;
  let end = points.length;
  while (start < end && isWhitespace(points[start] as string)) start++;
  while (end > start && isWhitespace(points[end - 1] as string)) end--;
  return points.slice(start, end);
}

/**
 * Non-overlapping occurrences of `needle` in `haystack`, scanning left to right and resuming at the
 * end of each one. Knuth-Morris-Pratt, so a long quote that nearly matches everywhere stays linear.
 */
function findAll(haystack: readonly string[], needle: readonly string[]): number[] {
  const failure: number[] = [0];
  for (let i = 1, k = 0; i < needle.length; i++) {
    while (k > 0 && needle[i] !== needle[k]) k = failure[k - 1] as number;
    if (needle[i] === needle[k]) k++;
    failure.push(k);
  }

  const found: number[] = [];
  for (let i = 0, k = 0; i < haystack.length; i++) {
    while (k > 0 && haystack[i] !== needle[k]) k = failure[k - 1] as number;
    if (haystack[i] === needle[k]) k++;
    if (k === needle.length) {
      found.push(i - k + 1);
      k = 0;
    }
  }
  return found;
}

/** An unpaired surrogate is not text, and offering one is a mistake by the caller. */
function assertText(text: string, what: string): void {
  if (/\p{Surrogate}/u.test(text)) throw new RangeError(`${what} has an unpaired surrogate`);
}

/** The quote as each pass searches for it, or `undefined` when nothing is left to search for. */
type Needle = { readonly exact: string[]; readonly folded: string[] };

function needleOf(quote: string): Needle | undefined {
  assertText(quote, "quote");
  const exact = trimWhitespace(Array.from(quote));
  const folded = trimWhitespace(fold(exact).points);
  return exact.length === 0 || folded.length === 0 ? undefined : { exact, folded };
}

const isDeleted = (point: string | undefined): boolean =>
  point !== undefined && DELETED.has(point.codePointAt(0) as number);

/** A source split into code points once, so several quotes can be matched against it. */
class Source {
  readonly points: string[];
  private foldedText: Folded | undefined;

  constructor(text: string) {
    assertText(text, "source");
    this.points = Array.from(text);
  }

  get folded(): Folded {
    this.foldedText ??= fold(this.points);
    return this.foldedText;
  }

  slice(start: number, end: number): string {
    return this.points.slice(start, end).join("");
  }

  /** The nearest code point from `at` in `step` direction that folding does not delete. */
  private neighbour(at: number, step: 1 | -1): string | undefined {
    let i = at;
    while (isDeleted(this.points[i])) i += step;
    return this.points[i];
  }

  /**
   * The word-edge rule, checked on the original text so `art` does not match inside `particle`.
   * Code points that folding deletes are ignored inside the span as well as outside it.
   */
  private hasWordEdges(start: number, end: number): boolean {
    let first = start;
    while (first < end && isDeleted(this.points[first])) first++;
    if (first === end) return true;
    let last = end - 1;
    while (isDeleted(this.points[last])) last--;
    if (isWordCharacter(this.points[first]) && isWordCharacter(this.neighbour(first - 1, -1)))
      return false;
    return !(isWordCharacter(this.points[last]) && isWordCharacter(this.neighbour(last + 1, 1)));
  }

  matches({ exact, folded }: Needle): Match[] {
    const toMatch = (start: number, end: number, matchedFolded: boolean): Match => ({
      start,
      end,
      slice: this.slice(start, end),
      matchedFolded,
    });

    const exactMatches = findAll(this.points, exact)
      .map((start) => toMatch(start, start + exact.length, false))
      .filter((m) => this.hasWordEdges(m.start, m.end));
    if (exactMatches.length > 0) return exactMatches;

    const { points, starts, ends } = this.folded;
    return findAll(points, folded)
      .filter((at) => {
        // Folding an ellipsis gives three characters with one origin; an occurrence may not cut one.
        const last = at + folded.length - 1;
        return starts[at - 1] !== starts[at] && starts[last + 1] !== starts[last];
      })
      .map((at) => toMatch(starts[at] as number, ends[at + folded.length - 1] as number, true))
      .filter((m) => this.hasWordEdges(m.start, m.end));
  }
}

/** Every span where `quote` occurs in `source`. */
export function findMatches(source: string, quote: string): Match[] {
  const text = new Source(source);
  const needle = needleOf(quote);
  return needle === undefined ? [] : text.matches(needle);
}

/** Whether `quote` is in `source`, with the first occurrence and the number of occurrences. */
export function verify(source: string, quote: string): VerifyResult {
  const [first, ...rest] = findMatches(source, quote);
  if (first === undefined) return { found: false };
  return { found: true, ...first, occurrences: rest.length + 1 };
}

/** A line feed, then deleted characters and whitespace other than a line feed, then a line feed. */
const BLANK_LINE = /\n[\t\r \u00a0\u2002-\u200a\u202f\u3000\u200b-\u200d\u2060\ufeff\u00ad]*\n/;

function countWords(text: string): number {
  let words = 0;
  let inWord = false;
  for (const point of text) {
    const word = isWordCharacter(point);
    if (word && !inWord) words++;
    inWord = word;
  }
  return words;
}

/** Resolves quotes to non-overlapping anchors in one source, dropping each failure with a reason. */
export function resolve(
  source: string,
  targets: readonly Target[],
  limits: ResolveLimits = {},
): Resolution {
  const maxWords = limits.maxWords ?? DEFAULT_MAX_WORDS;
  const maxTargets = limits.maxTargets ?? DEFAULT_MAX_TARGETS;
  const text = new Source(source);
  for (const { quote } of targets) assertText(quote, "quote");
  const anchors: Anchor[] = [];
  const dropped: { target: number; reason: DropReason }[] = [];

  for (const [target, { quote, occurrence }] of targets.entries()) {
    const reason = (): DropReason | Match => {
      if (anchors.length >= maxTargets) return "over_target_limit";
      const needle = needleOf(quote);
      if (needle === undefined) return "empty_quote";
      const found = text.matches(needle);
      if (found.length === 0) return "not_found";

      let chosen: Match | undefined;
      if (occurrence !== undefined) {
        chosen = Number.isInteger(occurrence) ? found[occurrence] : undefined;
        if (chosen === undefined) return "bad_occurrence";
      } else {
        if (found.length > 1) return "ambiguous";
        chosen = found[0] as Match;
      }

      if (BLANK_LINE.test(chosen.slice)) return "crosses_paragraph";
      const words = countWords(chosen.slice);
      if (words === 0) return "no_words";
      if (words > maxWords) return "too_many_words";
      const { start, end } = chosen;
      if (anchors.some((a) => start < a.end && a.start < end)) return "overlaps_earlier";
      return chosen;
    };

    const outcome = reason();
    if (typeof outcome === "string") dropped.push({ target, reason: outcome });
    else anchors.push({ target, ...outcome });
  }

  return {
    contentHash: createHash("sha256").update(source, "utf8").digest("hex"),
    anchors,
    dropped,
  };
}
