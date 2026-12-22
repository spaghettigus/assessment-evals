# Changelog

0.1.0 and 0.2.0 each have a note in [`docs/notes/`](docs/notes/) on what I learned while building them.

## 0.3.0 (2026-12-22)

- American spelling throughout. In `ed_eval.harness`, `normalise`, `finalise` and `Finalised` are now `normalize`,
  `finalize` and `Finalized`.
- The README opens with what the checks catch, the case study is in plainer words, and the diagrams fit a phone
  (`docs/diagrams/`).
- [A study with real models](python/studies/answer_keys/README.md): 500 questions written by Claude Haiku 5.5, then
  checked by `math_verify` and by two models. It was a tie.
- `item_analysis`, in Python: difficulty, discrimination and Cronbach's alpha from a class's answers, and a flag for a
  question whose answer key looks wrong. Spec: [`spec/item_analysis.md`](spec/item_analysis.md).
- Corrected: the case study said a job has one retry budget. Each run of a job gets its own.

## 0.2.1 (2026-12-21)

- `just differential`: the same generated inputs through every language, failing on any disagreement. It runs in CI
  with a fixed seed, and weekly with a new one.
- Fixed: for an equation with a fault on each side, `math_verify` in Rust and Python reported the left side's
  evaluation fault before the right side's parsing fault. In TypeScript, an option with an
  empty `±` value had the same kind of fault. Three vectors added, 226 in all.
- Corrected two statements in the case study, about stranded jobs and about checking references.
- The sample report says which real failure each scripted one stands for.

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
