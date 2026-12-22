# Specs and test vectors

Each module in this repository is defined here once and implemented in more than one language. The spec states the
behavior, and the vector file in `test-vectors/` states the expected result for each input. An implementation is
correct when every vector for its module passes. No implementation is checked against another.

| Module | Spec | Implemented in |
|---|---|---|
| `math_verify` | [math_verify.md](math_verify.md) | Rust, Python, TypeScript |
| `grounding` | [grounding.md](grounding.md) | Rust, Python, TypeScript, Dart |
| `stats` | [stats.md](stats.md) | Python, TypeScript, Dart |

Two more specs, [harness.md](harness.md) and [item_analysis.md](item_analysis.md), are implemented in Python only and have
no vectors. Their tests are ordinary unit tests.

## Vector files

A vector file is one JSON object:

```json
{
  "module": "stats",
  "version": 1,
  "cases": [
    { "id": "wilson-zero-of-ten", "op": "wilson", "input": {}, "expected": {}, "note": "" }
  ]
}
```

- `id` is unique within the file and is what a failing test reports.
- `op` names the function under test. Each spec lists its operations and the shape of `input` and `expected`.
- `note` says why the case exists. It is documentation and is never read by a test.

Every implementation's vector test must:

1. load the file from `spec/test-vectors/` (no copies inside a language directory);
2. run every case, and fail on an `op` it does not recognize, so a new case cannot be skipped silently;
3. compare the whole `expected` object, and fail if the result carries a field the vector does not list.

## Conventions shared by every module

- Text offsets are Unicode code points. A language's native string index is not portable: Dart and JavaScript
  count UTF-16 code units, Rust counts bytes, and Python counts code points. Every `start` and `end` in a spec is
  a code point index into the original text, and `end` is exclusive. An implementation converts at its boundary.
- Floats are compared with an absolute tolerance of `1e-9`, and every other value is compared exactly.
- An input the module cannot handle produces a result that says so (`skipped`, `invalid`, a named drop reason).
  Throwing is reserved for a mistake by the caller, such as a missing field.
- Every size limit has a default in the spec and can be changed by the caller. The vectors state the limits they
  use when these differ from the defaults.
