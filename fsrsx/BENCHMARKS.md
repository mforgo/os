# Benchmarks (fsrsx)

No Criterion benchmark suite is checked in yet. Until one lands, measure
scheduler and optimizer cost with a small release-mode harness rather than
`cargo bench` (the workspace has no `benches/` target, so `cargo bench`
would run nothing).

```bash
# correctness first
cargo test --release --manifest-path fsrsx/Cargo.toml

# ad-hoc timing (example: run an existing test body under --release and time it)
time cargo test --release --manifest-path fsrsx/Cargo.toml -- --nocapture
```

When adding benchmarks:
- Add them under `fsrsx/crates/core/benches/` with a `[[bench]]` entry, then
  run `cargo bench --manifest-path fsrsx/Cargo.toml`.
- Use release builds for meaningful numbers.
- Compare against reference fixtures for correctness first; performance second.
- Record environment (CPU/Rust version) when publishing results.
