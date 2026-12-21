# Rust

A Cargo workspace with two library crates. `math_verify` checks computed multiple-choice answer keys
with exact rational and polynomial arithmetic. `grounding` resolves a quotation to an exact span of
a source text. Both implement the specs in `../spec` and run every case in `../spec/test-vectors`.

The toolchain is the one pinned in `../mise.toml`. Run these from this directory:

```sh
cargo fmt --all -- --check
cargo clippy --workspace --all-targets -- -D warnings
cargo test --workspace
```
