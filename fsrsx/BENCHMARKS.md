# Benchmarks (fsrsx)

Benchmarks are collected to track scheduling performance and optimizer cost. Run locally:

```bash
cargo bench -p fsrsx
```

Notes:
- Use release builds for meaningful numbers.
- Compare against reference fixtures for correctness first; performance second.
- Record environment (CPU/Rust version) when publishing results.
