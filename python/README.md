# Python implementation

Standard-library Python 3.12 or newer, with no runtime dependencies.
It implements `math_verify`, `grounding`, `stats` and `item_analysis` from `../spec`.
The code is in `src/ed_eval`. `tests/test_vectors.py` runs every case in `../spec/test-vectors`.
`item_analysis` has no vectors, and `tests/test_item_analysis.py` checks it against published figures.

Install and check, from this directory:

    uv sync
    uv run ruff format --check .
    uv run ruff check .
    uv run mypy --strict src examples studies
    uv run pytest -q

## Harness

`ed_eval.harness` is an evaluation harness for a pipeline that calls a language model, specified in
`../spec/harness.md`. The table lists its modules. It makes no network calls: a model is any function from a
request to a response, both JSON objects.

| Module | What it does |
|---|---|
| `item_flaws` | Reports structural flaws in a multiple-choice item. |
| `replay` | Normalizes volatile values, records model calls, and replays them in `exact` or `structural` mode. |
| `soft_check` | Counts met, missed and skipped observations, with a miss rate that leaves out skipped ones. |
| `pairwise` | Builds blind judge requests in both orders and counts a win only when both orders agree. |
| `agreement` | Joins two grade sets, computes Cohen's kappa, and settles disagreements by adjudication. |
| `gate` | Classes failures and decides whether a run is a gate or `not_a_gate`. |
| `runner` | Runs scenarios with retries, an injectable clock and an optional early stop. |
| `report` | Renders the run as Markdown. |

`examples/quiz_pipeline.py` runs all of it on a scripted pipeline that writes fraction questions and quotes a short
passage. It prints the report, and `examples/report.md` is the checked-in output. A test keeps the two equal, and another replays the
candidate's recorded model calls in `exact` mode.

    uv run python examples/quiz_pipeline.py

`just python` runs the checks listed at the top of this file, and `just demo` prints the example report.
