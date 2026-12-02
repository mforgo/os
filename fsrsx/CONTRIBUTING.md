# Contributing to fsrsx

## Development
```bash
# from the repo root
cargo test --manifest-path fsrsx/Cargo.toml
```

Benchmarks are not checked in yet; see [BENCHMARKS.md](BENCHMARKS.md) for the
current approach and how to add a Criterion suite.

## Style
- Follow Rust API guidelines.
- Add tests for new functionality.
- Update docs when behavior changes.

## Issues
- Report bugs with reproduction steps and fixture data when possible.
