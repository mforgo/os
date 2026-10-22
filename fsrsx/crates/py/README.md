# fsrsx-py

PyO3 bindings (Python module `fsrsx`) for `fsrsx-core` — design `02-fsrs-engine.md` §2.9.
Thin marshalling only: all scheduling math lives in `crates/core`.

## Build

```sh
cargo build --manifest-path fsrsx/crates/py/Cargo.toml --features extension-module   # debug cdylib
# no pip/maturin on this host: import the cdylib directly
cp fsrsx/target/debug/libfsrsx_py.so /tmp/fsrsx_mod/fsrsx.so   # PyInit_fsrsx
```

`--features extension-module` is required for the shipped artifact: it leaves
the Python C-API symbols unresolved so the *interpreter* supplies them at
import time, keeping `fsrsx.so` a relocatable extension module. See
[Feature flags](#feature-flags) below for why it is not the default.

### Packaging / installing into an interpreter

`pyproject.toml` (maturin backend) enables the standard path once maturin is
available:

```sh
pip install maturin          # or: uvx maturin
maturin develop --manifest-path fsrsx/crates/py/Cargo.toml   # into the active venv
# or build an abi3 wheel:
maturin build --manifest-path fsrsx/crates/py/Cargo.toml --release
```

Hosts without maturin/pip can use the bundled fallback installer, which builds
with `cargo` and copies the cdylib into a writable site-packages as `fsrsx.so`
(prefers the user site, so no root needed):

```sh
python3 fsrsx/crates/py/install_pyext.py [--release]
python3 -c "import fsrsx; print(fsrsx.__version__, fsrsx.PARAM_COUNT)"
```

## Smoke test

```sh
python3 fsrsx/crates/py/smoke_test.py        # auto-locates the built .so, exits non-zero on failure
```

### Feature flags

`extension-module` is an opt-in crate feature, because the two artifacts need
opposite settings:

| Artifact | `extension-module` | Why |
|---|---|---|
| shipped `fsrsx.so` (cdylib) | **on** | the interpreter supplies the Python C-API symbols at import time, so the `.so` stays relocatable and never hard-links `libpython` |
| Rust test harness (`cargo test`) | **off** (default) | the harness is an *executable* and must resolve every symbol at link time, so it links `libpython` itself |

Building the cdylib without the feature would hard-link `libpython` and could
bind a second copy of it at import time; enabling it for `cargo test` would
fail to link with `undefined symbol: PyEval_RestoreThread` and friends.

`cargo test` therefore works out of the box — no `RUSTFLAGS` needed — and the
crate's 6 Rust unit tests run:

```sh
cargo test --manifest-path fsrsx/crates/py/Cargo.toml
```

maturin enables the feature automatically via `[tool.maturin] features` in
`pyproject.toml`; `install_pyext.py` passes `--features extension-module`
explicitly.

## API sketch

```python
import fsrsx
fsrsx.__version__, fsrsx.PARAM_COUNT        # "0.1.0", 21
fsrsx.Scheduler.default_params()            # list[float], len 21
s = fsrsx.Scheduler(0.9, True)              # (desired_retention, enable_short_term, params=None)
plan = s.schedule(fsrsx.CardState(), 1700000000000)
plan["good"]                                # state fields + interval_days (again/hard/good/easy)
card = s.review(card, rating=3, delta_t_days=0.0, duration_ms=-1, same_day=None)
s.memory_state_from_sm2(2.5, 10, 0)         # CardState | None (non-finite ease -> None)
c = fsrsx.CardState(stability=1.0, state="review"); c.to_dict() / fsrsx.CardState.from_dict(d)
```

## Notes

- pyo3 0.30.1, features `abi3-py39` (single abi3 wheel for Py >= 3.9) plus the crate's own opt-in `extension-module` feature.
- Python 3.14.7 host: no `PYO3_USE_ABI3_FORWARD_COMPATIBILITY` needed (pyo3 0.30 knows 3.14).
- Errors: contract violations -> `ValueError`; core `Option` -> `None`; floats `f64`, timestamps `i64` (no truncation).
