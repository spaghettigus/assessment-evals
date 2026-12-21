# assessment-evals, TypeScript

This is the TypeScript implementation of three modules from the specs in `../spec`: `math_verify`
(exact answer-key checks), `grounding` (quotation spans in a source text) and `stats` (small-sample
statistics). It has no runtime dependencies and needs Node 22 or newer.

```
pnpm install
pnpm test                          # vector tests, then property tests
pnpm exec tsc --noEmit             # strict type check
pnpm exec prettier --check .       # formatting
```

`test/vectors.test.ts` runs every case in `../spec/test-vectors/`.
