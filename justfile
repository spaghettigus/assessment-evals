# One recipe per language, and `verify` for all of them. Each recipe runs the
# formatter check, the linter and the tests, in that order, and stops at the
# first failure.

default: verify

# Everything CI runs.
verify: vectors rust python typescript dart

# The vector files are valid JSON with unique case ids.
vectors:
    python3 spec/check_vectors.py

rust:
    cd rust && cargo fmt --all -- --check
    cd rust && cargo clippy --workspace --all-targets -- -D warnings
    cd rust && cargo test --workspace

python:
    cd python && uv sync --quiet
    cd python && uv run ruff format --check .
    cd python && uv run ruff check .
    cd python && uv run mypy --strict src examples
    cd python && uv run pytest -q

# Prints the example evaluation report (python/examples/report.md is its checked-in output).
demo:
    cd python && uv sync --quiet
    cd python && uv run python examples/quiz_pipeline.py

typescript:
    cd typescript && pnpm install --frozen-lockfile --silent
    cd typescript && pnpm exec prettier --check .
    cd typescript && pnpm exec tsc --noEmit
    cd typescript && pnpm test

dart:
    cd dart && dart pub get
    cd dart && dart format --output=none --set-exit-if-changed .
    cd dart && dart analyze --fatal-infos
    cd dart && dart test
