#!/usr/bin/env python3
"""Smoke test for the fsrsx PyO3 module (crates/py).

Usage:
    python3 crates/py/smoke_test.py

Expects `fsrsx` to be importable via PYTHONPATH. If the import fails, falls
back to locating the locally built cdylib (target/debug/libfsrsx_py.so),
copying it to a temp dir as `fsrsx.so` (PyInit_fsrsx) and retrying.

Exits non-zero on any failure.
"""

import math
import os
import shutil
import sys
import tempfile

FAILURES = []


def check(cond, msg):
    if cond:
        print(f"ok   - {msg}")
    else:
        print(f"FAIL - {msg}")
        FAILURES.append(msg)


def import_fsrsx():
    try:
        import fsrsx  # noqa: F401

        return fsrsx
    except ImportError:
        pass
    # Fallback: build the cdylib and import it under its module name.
    here = os.path.dirname(os.path.abspath(__file__))
    root = os.path.abspath(os.path.join(here, "..", ".."))
    candidates = [
        os.path.join(root, "target", "debug", "libfsrsx_py.so"),
        os.path.join(root, "target", "release", "libfsrsx_py.so"),
        os.path.join(root, "target", "debug", "libfsrsx_py.dylib"),
        os.path.join(here, "target", "debug", "libfsrsx_py.so"),
    ]
    lib = next((c for c in candidates if os.path.exists(c)), None)
    if lib is None:
        print("FAIL - cannot import fsrsx and no built libfsrsx_py.* found; "
              "run: cargo build --manifest-path crates/py/Cargo.toml",
              file=sys.stderr)
        sys.exit(2)
    tmp = tempfile.mkdtemp(prefix="fsrsx_smoke_")
    dest = os.path.join(tmp, "fsrsx.so")
    shutil.copyfile(lib, dest)
    sys.path.insert(0, tmp)
    try:
        import fsrsx  # noqa: F811
    except ImportError as exc:
        print(f"FAIL - import from {dest} failed: {exc}", file=sys.stderr)
        sys.exit(2)
    return fsrsx


fsrsx = import_fsrsx()

# --- import + constants -----------------------------------------------------
check(getattr(fsrsx, "__version__", None) is not None,
      f"__version__ present ({fsrsx.__version__})")
check(getattr(fsrsx, "PARAM_COUNT", None) == 21,
      f"PARAM_COUNT == 21 ({fsrsx.PARAM_COUNT})")
params = fsrsx.Scheduler.default_params()
check(isinstance(params, list) and len(params) == 21,
      f"default_params() is a list of 21 (got {len(params)})")
check(all(isinstance(p, float) and math.isfinite(p) for p in params),
      "default_params() are finite floats")
check(len(fsrsx.DEFAULT_PARAMS) == 21, "DEFAULT_PARAMS module constant length 21")

# --- Scheduler construction -------------------------------------------------
try:
    sched = fsrsx.Scheduler()
    check(True, "Scheduler() default construction")
except Exception as exc:  # noqa: BLE001
    check(False, f"Scheduler() default construction ({exc})")
    sys.exit(1)

sched095 = fsrsx.Scheduler(desired_retention=0.95, enable_short_term=False,
                           params=params)
check(True, "Scheduler(0.95, short-term off, explicit params)")
try:
    fsrsx.Scheduler(params=[0.1] * 5)
    check(False, "Scheduler(params=5 values) must raise ValueError")
except ValueError:
    check(True, "Scheduler(params=5 values) raises ValueError")

# --- schedule: new card -----------------------------------------------------
card = fsrsx.CardState()
check(card.state == "new" and card.stability == 0.0
      and card.retrievability is None and card.last_review == 0
      and card.lapses == 0 and card.reps == 0,
      "fresh CardState() defaults")

now_ms = 1_700_000_000_000
plan = sched.schedule(card, now_ms)
check(set(plan) == {"again", "hard", "good", "easy"},
      f"schedule() has 4 rating outcomes ({sorted(plan)})")
for name, outcome in plan.items():
    check(isinstance(outcome["interval_days"], float)
          and outcome["interval_days"] > 0.0
          and math.isfinite(outcome["interval_days"]),
          f"{name}: positive finite interval_days ({outcome['interval_days']})")
    check(set(outcome) == {"stability", "difficulty", "retrievability",
                           "last_review", "lapses", "reps", "state",
                           "interval_days"},
          f"{name}: outcome has state fields + interval_days")
    check(isinstance(outcome["last_review"], int),
          f"{name}: last_review is int")
check(plan["good"]["interval_days"] > plan["again"]["interval_days"],
      "good interval > again interval on a new card")

# --- review chain: new -> good -> review; again -> lapse --------------------
good1 = sched.review(card, 3, 0.0)
check(good1.state == "review", f"new + good -> review state ({good1.state})")
check(good1.reps == 1 and good1.lapses == 0, "reps=1, lapses=0 after first review")
check(isinstance(good1.last_review, int) and good1.last_review == 0,
      "new-card review keeps caller timeline (last_review == 0)")
check(isinstance(good1.stability, float) and good1.stability > 0
      and math.isfinite(good1.stability),
      f"post-review stability finite ({good1.stability})")

again = sched.review(good1, 1, 5.0, duration_ms=1200)
check(again.state == "relearning", f"review + again -> relearning ({again.state})")
check(again.lapses == 1, f"lapses incremented to 1 ({again.lapses})")
check(again.reps == 2, f"reps incremented to 2 ({again.reps})")
check(again.last_review == good1.last_review + 5 * 86_400_000,
      "review advances last_review by delta_t_days")

hard = sched.review(good1, 2, 5.0, same_day=False)
check(hard.state == "review", "explicit same_day=False keeps review state")

# --- sm2 conversion ---------------------------------------------------------
sm2 = sched.memory_state_from_sm2(2.5, 10, 0)
check(sm2 is not None and isinstance(sm2, fsrsx.CardState),
      "memory_state_from_sm2(2.5, 10, 0) returns CardState")
if sm2 is not None:
    check(math.isfinite(sm2.stability) and sm2.stability > 0,
          f"sm2 stability finite ({sm2.stability})")
    check(sm2.state == "review", f"sm2 with interval>0 -> review ({sm2.state})")
check(sched.memory_state_from_sm2(float("nan"), 10, 0) is None,
      "sm2 non-finite ease -> None")
check(sched.memory_state_from_sm2(float("inf"), 10, 0) is None,
      "sm2 infinite ease -> None")

# --- CardState dict round-trip ---------------------------------------------
orig = fsrsx.CardState(stability=1.5, difficulty=6.0, retrievability=0.9,
                       last_review=1_700_000_000_000, lapses=1, reps=2,
                       state="review")
d = orig.to_dict()
check(isinstance(d, dict) and len(d) == 7, "to_dict() has 7 keys")
import json
json.dumps(d)  # must not raise
check(True, "to_dict() is JSON-able")
back = fsrsx.CardState.from_dict(d)
check(back.to_dict() == d, "from_dict(to_dict(x)) == x")
for attr in ("stability", "difficulty", "retrievability", "last_review",
             "lapses", "reps", "state"):
    check(getattr(back, attr) == getattr(orig, attr), f"round-trip field {attr}")

# state string round-trip on a live object
for s in ("new", "learning", "review", "relearning"):
    orig.state = s
    check(orig.state == s, f"state setter/getter round-trip {s!r}")
try:
    orig.state = "archived"
    check(False, "state='archived' must raise ValueError")
except ValueError:
    check(True, "state='archived' raises ValueError")

# schedule() outcome dict feeds from_dict (extra interval_days tolerated)
rebuilt = fsrsx.CardState.from_dict(plan["good"])
check(rebuilt.state == plan["good"]["state"]
      and rebuilt.stability == plan["good"]["stability"],
      "from_dict accepts schedule() outcome dict")

# --- summary ----------------------------------------------------------------
if FAILURES:
    print(f"\n{len(FAILURES)} failure(s):", file=sys.stderr)
    for f in FAILURES:
        print(f"  - {f}", file=sys.stderr)
    sys.exit(1)
print("\nAll smoke tests passed.")
