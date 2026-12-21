# Changelog

Each release has a short note in [`docs/notes/`](docs/notes/) on what was learned while building it.

## 0.2.0 (2026-12-21)

- `harness`, in Python: item-flaw rules, record and replay of model calls, soft checks, pairwise judging in both
  orders, grader agreement with adjudication, failure classes and a release gate, a runner and a Markdown report.
  Spec: [`spec/harness.md`](spec/harness.md).
- An end-to-end example with scripted models and judges, and its report:
  [`python/examples/report.md`](python/examples/report.md).

## 0.1.0 (not tagged: first published together with 0.2.0)

- Specs and shared test vectors for `math_verify`, `grounding` and `stats`: 223 cases.
- `math_verify` in Rust, Python and TypeScript.
- `grounding` in Rust, Python, TypeScript and Dart.
- `stats` in Python, TypeScript and Dart.
- A computed comparison of two rules for judging a change from a few evaluation runs
  (`python/tests/test_false_flags.py`), with a note:
  [Comparing two small sets of evaluation runs](docs/notes/0.1-comparing-small-eval-runs.md).
- A description of the production system, without its code:
  [Architecture and evaluation](docs/architecture-and-evals.md).
