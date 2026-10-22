#!/usr/bin/env python3
"""Install the `fsrsx` PyO3 extension module into the current interpreter.

Fallback installer for hosts without `maturin` (e.g. this dev box): builds the
cdylib with `cargo` and copies it into ``site-packages`` as ``fsrsx.so``
(PyInit_fsrsx). Idempotent — safe to re-run; rebuilds when the cdylib is stale.

Usage:
    python3 crates/py/install_pyext.py [--release]

Prefer `maturin develop` / `pip install .` when maturin is available; this
script exists so the academic-api can depend on `fsrsx` without a PyPI wheel.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent  # fsrsx/
MODULE_NAME = "fsrsx"


def _cdylib_candidates(profile: str) -> list[Path]:
    out = ROOT / "target" / profile
    names = [f"libfsrsx_py.so", f"libfsrsx_py.dylib", f"fsrsx_py.dll"]
    return [out / n for n in names]


def _cargo_build(release: bool) -> None:
    cmd = [
        "cargo",
        "build",
        "--manifest-path",
        str(HERE / "Cargo.toml"),
        "--features",
        "extension-module",
    ]
    if release:
        cmd.append("--release")
    print(f"+ {' '.join(cmd)}", file=sys.stderr)
    subprocess.run(cmd, check=True, cwd=ROOT)


def _site_packages() -> Path:
    """Directory where an importable top-level ``fsrsx.so`` should land.

    Prefer a *writable* location: user site first (no root needed), then the
    first writable system site, else the interpreter's own site-packages.
    """
    import site

    candidates: list[Path] = []
    try:
        usersite = Path(site.getusersitepackages())
        candidates.append(usersite)
    except Exception:  # noqa: BLE001 - site may be disabled
        pass
    candidates.extend(Path(p) for p in site.getsitepackages())
    candidates.append(
        Path(sys.prefix) / "lib" / f"python{sys.version_info.major}.{sys.version_info.minor}" / "site-packages"
    )

    for path in candidates:
        try:
            path.mkdir(parents=True, exist_ok=True)
            probe = path / ".fsrsx_write_probe"
            probe.touch()
            probe.unlink()
            return path
        except OSError:
            continue
    return candidates[0]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", action="store_true", help="build the optimized cdylib")
    args = parser.parse_args()

    profile = "release" if args.release else "debug"
    dest_dir = _site_packages()
    dest = dest_dir / f"{MODULE_NAME}.so"

    lib = next((c for c in _cdylib_candidates(profile) if c.exists()), None)
    if lib is None or (lib.exists() and _is_stale(lib)):
        _cargo_build(args.release)
        lib = next((c for c in _cdylib_candidates(profile) if c.exists()), None)
    if lib is None:
        print(f"error: no built cdylib found under {ROOT / 'target' / profile}", file=sys.stderr)
        return 2

    dest_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(lib, dest)
    print(f"installed {lib} -> {dest}")

    # Verify the import works from a clean subprocess.
    check = subprocess.run(
        [sys.executable, "-c", f"import {MODULE_NAME} as m; print(m.__version__, m.PARAM_COUNT)"],
        capture_output=True,
        text=True,
    )
    if check.returncode != 0:
        print(f"error: import check failed:\n{check.stderr}", file=sys.stderr)
        return 3
    print(f"import ok: fsrsx {check.stdout.strip()}")
    return 0


def _is_stale(lib: Path) -> bool:
    """True when Rust sources are newer than the built cdylib."""
    lib_mtime = lib.stat().st_mtime
    srcs = list((ROOT / "crates").rglob("*.rs")) + [ROOT / "Cargo.toml", HERE / "Cargo.toml"]
    return any(p.exists() and p.stat().st_mtime > lib_mtime for p in srcs)


if __name__ == "__main__":
    raise SystemExit(main())
