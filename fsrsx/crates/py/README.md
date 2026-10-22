# fsrsx-py

PyO3 bindings (Python module `fsrsx`) for `fsrsx-core` — design `02-fsrs-engine.md` §2.9.
Thin marshalling only: all scheduling math lives in `crates/core`.

## Build

```sh
cargo build --manifest-path fsrsx/crates/py/Cargo.toml   # debug cdylib
# no pip/maturin on this host: import the cdylib directly
cp fsrsx/target/debug/libfsrsx_py.so /tmp/fsrsx_mod/fsrsx.so   # PyInit_fsrsx
```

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

### `cargo test` link caveat (inherent PyO3 cdylib limitation)

Plain `cargo test --manifest-path fsrsx/crates/py/Cargo.toml` — and therefore a
workspace-wide `cargo test` over `fsrsx/` — fails while **linking the crate's
`lib test` harness**:

```text
ld.lld: error: undefined symbol: PyEval_RestoreThread
ld.lld: error: undefined symbol: PyGILState_Ensure
ld.lld: error: undefined symbol: PyTuple_Type
```

Why this is not a build-config bug: `extension-module` deliberately leaves the
Python C-API symbols unresolved so the *interpreter* supplies them when it
imports `fsrsx.so`. The Rust test harness, however, is an executable —
executables must resolve every symbol at link time, and a `cdylib`'s test
harness never links `libpython`. Dropping `extension-module` is not an option:
the cdylib would hard-link `libpython` and stop being a relocatable extension
module (and could bind a second copy of libpython at import time).

To run the Rust unit tests, link `libpython` into the harness explicitly for
that invocation (verified here: 6/6 tests pass):

```sh
RUSTFLAGS="-l python$(python3 -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")')" \
  cargo test --manifest-path fsrsx/crates/py/Cargo.toml
```

Without the flag only the harness link fails; the tests themselves are green
(verified above). `fsrsx-core` is unaffected —
`cargo test --manifest-path fsrsx/crates/core/Cargo.toml` stays green — and the
authoritative checks for this crate are `cargo build` + `smoke_test.py`, both
of which pass.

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

- pyo3 0.30.1, features `abi3-py39` + `extension-module` (single abi3 wheel for Py >= 3.9).
- Python 3.14.7 host: no `PYO3_USE_ABI3_FORWARD_COMPATIBILITY` needed (pyo3 0.30 knows 3.14).
- Errors: contract violations -> `ValueError`; core `Option` -> `None`; floats `f64`, timestamps `i64` (no truncation).
