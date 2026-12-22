# One recipe per language, and `verify` for all of them. Each recipe runs the
# formatter check, the linter and the tests, in that order, and stops at the
# first failure.

default: verify

# Everything CI runs.
verify: vectors rust python typescript dart differential-check differential

# The vector files are valid JSON with unique case ids.
vectors:
    python3 spec/check_vectors.py

rust:
    cd rust && cargo fmt --all -- --check
    cd rust && cargo clippy --workspace --all-targets -- -D warnings
    cd rust && cargo test --workspace

python:
    python3 docs/diagrams/draw.py --check
    cd python && uv sync --quiet
    cd python && uv run ruff format --check .
    cd python && uv run ruff check .
    cd python && uv run mypy --strict src examples studies
    cd python && uv run ruff check --config pyproject.toml ../docs/diagrams
    cd python && uv run ruff format --check --config pyproject.toml ../docs/diagrams
    cd python && uv run pytest -q

# Redraws the diagrams from their .toml files and updates the pages that show them.
diagrams:
    python3 docs/diagrams/draw.py

# Rebuilds the answer-key study's table from its saved replies. Free: nothing is sent to a model.
study:
    cd python && uv sync --quiet
    cd python && uv run python studies/answer_keys/study.py report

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

# Format, lint and type checks for the differential test's generator, comparer and four drivers.
# The Rust driver is also a member of the Rust workspace, so `just rust` checks it too.
differential-check:
    cd python && uv sync --quiet
    cd python && uv run ruff format --check --config pyproject.toml ../differential
    cd python && uv run ruff check --config pyproject.toml ../differential
    cd python && uv run mypy --strict src examples ../differential
    cd typescript && pnpm install --frozen-lockfile --silent
    cd typescript && pnpm exec prettier --config .prettierrc.json --check ../differential/typescript
    cd typescript && pnpm exec tsc --noEmit -p ../differential/typescript/tsconfig.json
    cd rust && cargo fmt -p differential -- --check
    cd rust && cargo clippy -p differential --all-targets -- -D warnings
    cd differential/dart && dart pub get
    cd differential/dart && dart format --output=none --set-exit-if-changed .
    cd differential/dart && dart analyze --fatal-infos

# Generates cases, runs them through every language and fails on any disagreement. The seed is
# printed first, and `just differential <seed> <count>` repeats a run exactly.
differential seed="20260101" count="10000":
    #!/usr/bin/env bash
    set -euo pipefail
    root="{{justfile_directory()}}"
    out="$root/differential/out"
    mkdir -p "$out"
    rm -f "$out"/*.json
    echo "differential: seed {{seed}}, {{count}} cases"
    python3 "$root/differential/generate.py" --seed "{{seed}}" --count "{{count}}" --out "$out/cases.json"
    (cd "$root/rust" && cargo build --quiet -p differential)
    (cd "$root/python" && uv sync --quiet)
    (cd "$root/typescript" && pnpm install --frozen-lockfile --silent)
    (cd "$root/differential/dart" && dart pub get > /dev/null)
    (cd "$root/rust" && cargo run --quiet -p differential -- "$out/cases.json" "$out/rust.json") &
    rust=$!
    (cd "$root/python" && uv run python ../differential/python/driver.py "$out/cases.json" "$out/python.json") &
    python=$!
    (cd "$root/typescript" && DIFFERENTIAL_CASES="$out/cases.json" DIFFERENTIAL_OUT="$out/typescript.json" pnpm exec vitest run --root ../differential/typescript --silent > "$out/typescript.log" 2>&1 || { cat "$out/typescript.log"; exit 1; }) &
    typescript=$!
    (cd "$root/differential/dart" && dart run bin/driver.dart "$out/cases.json" "$out/dart.json") &
    dart=$!
    status=0
    for pid in $rust $python $typescript $dart; do wait "$pid" || status=1; done
    if [ "$status" != 0 ]; then echo "a driver failed to run"; exit 1; fi
    python3 "$root/differential/compare.py" "$out/cases.json" "$out" --seed "{{seed}}"
