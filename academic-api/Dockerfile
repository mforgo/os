# syntax=docker/dockerfile:1
#
# Production image for academic-api (design/06 §6.3 — the `api`/`jobs` services).
#
# BUILD CONTEXT IS THE REPO ROOT, not this directory:
#   docker build -f academic-api/Dockerfile .
# The context must include the sibling packages — `mffkit/` is not published on
# PyPI and the API imports it at runtime (design/01 §1.5) — and the Rust
# crates whose artifacts the image ships (the fsrsx PyO3 extension, the
# apkg2fsrs CLI).
#
# Stage 1 builds the two Rust artifacts; stage 2 is the runtime image that
# actually ships them. The runtime image carries NO compiler and NO Rust
# toolchain — only the built wheel and the static-ish CLI binary.

# ---------------------------------------------------------------------------
# Stage 1 — build the Rust artifacts
# ---------------------------------------------------------------------------
FROM python:3.14 AS builder

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    RUSTUP_HOME=/usr/local/rustup \
    CARGO_HOME=/usr/local/cargo

# The same toolchain floor the CI jobs use (design/06 §6.4): 1.88 is what
# apkg2fsrs declares and what pyo3 0.30 requires.
RUN curl --proto '=https' --tlsv1.2 -sSf https://sh.rustup.rs \
      | sh -s -- -y --profile minimal --default-toolchain 1.88
ENV PATH="/usr/local/cargo/bin:${PATH}"

WORKDIR /src
# `fsrsx/` and `apkg2fsrs/` are copied whole: both crates use relative path
# dependencies (`../core`, `../lib`), so their layout must be preserved.
COPY fsrsx/ /src/fsrsx/
COPY apkg2fsrs/ /src/apkg2fsrs/

# The apkg2fsrs CLI is a pure-Rust binary; /api/v1/import/apkg shells out to
# it, so it has to exist in the image or the import endpoint stays unavailable.
RUN cargo build --release --manifest-path /src/apkg2fsrs/Cargo.toml

# The fsrsx PyO3 extension is the AUTHORITATIVE FSRS engine — without it the
# API falls back to the explicitly non-authoritative pure-Python scheduler
# (app/fsrs.py, design/02 §2.3). Built as a wheel so the runtime stage does
# not need a compiler.
RUN pip wheel --no-deps --wheel-dir /wheels /src/fsrsx/crates/py

# ---------------------------------------------------------------------------
# Stage 2 — runtime
# ---------------------------------------------------------------------------
FROM python:3.14-slim AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    # Inside the container the API must listen on every interface — the
    # host-side restriction to loopback is expressed by the compose port
    # mapping (127.0.0.1:8080:8080), not by the process bind.
    ACADEMIC_API_BIND=0.0.0.0 \
    ACADEMIC_API_PORT=8080 \
    ACADEMIC_API_DATA_DIR=/app/data \
    ACADEMIC_API_SKILL_TREE_DIR=/app/skill-tree \
    HOME=/home/app

COPY --from=builder /wheels /wheels
COPY --from=builder /src/apkg2fsrs/target/release/apkg2fsrs /usr/local/bin/apkg2fsrs

WORKDIR /app
# The math skill tree is data, not code: copy the validated datasets from the
# repo root context into the image (design/09 §8). app.skills.py reads them
# from ACADEMIC_API_SKILL_TREE_DIR and snapshots them into meta.db.
COPY design/skill-tree/ /app/skill-tree/
# mffkit and academic-api are installed from the local sources. mffkit is a
# sibling package that is NOT on PyPI; academic-api does not declare it as a
# runtime dependency (only the `dev` extra carries the pin), so it is
# installed explicitly here — the API imports mffkit at runtime for the
# ReCodEx/SIS/grade-calculation surfaces (design/01 §1.5).
COPY mffkit/ /src/mffkit/
COPY academic-api/ /src/academic-api/

# gunicorn is the WSGI server; it is an IMAGE-level runtime dependency and is
# deliberately not added to academic-api's package metadata (the library stays
# installable without a server).
RUN pip install /wheels/fsrsx-*.whl \
 && pip install /src/mffkit \
 && pip install /src/academic-api \
 && pip install gunicorn \
 && rm -rf /wheels /src

# Non-root runtime user. The uid/gid default to 1000 and can be overridden per
# deployment (`user:` in compose) so the ./data bind mount stays writable by
# the host user that owns it.
RUN set -eux; \
    if ! getent group 1000 >/dev/null; then groupadd --gid 1000 app; fi; \
    if ! getent passwd 1000 >/dev/null; then \
        useradd --uid 1000 --gid 1000 --create-home --shell /bin/sh app; \
    fi; \
    mkdir -p /app/data /home/app; \
    chown -R 1000:1000 /app /home/app

USER 1000:1000
WORKDIR /app
EXPOSE 8080

# Liveness probe against the app's own health endpoint (no curl in the slim
# image — urllib is already there).
HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import sys,urllib.request; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/api/v1/admin/health', timeout=4).status == 200 else 1)"]

# `exec` so gunicorn receives SIGTERM directly (docker stop) instead of the
# shell forwarding it. One worker with threads: the scheduler is a
# BackgroundScheduler, and a second worker would run every schedule twice.
CMD ["sh", "-c", "exec gunicorn --bind ${ACADEMIC_API_BIND:-0.0.0.0}:${ACADEMIC_API_PORT:-8080} --workers 1 --threads 4 --timeout 120 --access-logfile - --error-logfile - 'app:create_app()'"]
