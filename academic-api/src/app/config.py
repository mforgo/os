"""Application configuration for academic-api.

All configuration is sourced from environment variables with safe defaults;
no plaintext secrets live in the repo (design/06 §6.6 — secrets via `.env`
template / mounted files, never committed).

Network posture per design/06 §6.2: the API binds to Tailscale only
(`tailscale0`, firewall blocks other interfaces); the default bind is
loopback and is meant to be fronted by a reverse proxy bound to the
Tailscale IP. `TAILSCALE_ONLY` records that posture for `/admin/config`.

Feature flags (`SIS_ENABLED`, `SIS_AUTOMATION`) are passed through from the
environment and mirror `mffkit.sis.SisConfig` when mffkit is importable
(design/01 §1.5 — mffkit ↔ api contract), falling back to direct env reads
so the app imports cleanly before/without mffkit.

FSRS extension flags (`FSRSX_ENABLE_RT`, `FSRSX_INTERLEAVE_WITH_SIBLINGS`) are
opt-in knobs for design/02's fsrsx extras (short-term/realtime scheduling and
sibling-aware session planning). They default to OFF so the served behaviour
stays identical until an operator enables them, and they are exposed via
``AppConfig.public_flags`` for ``GET /admin/config``.

Lifecycle switches (not feature flags): `ACADEMIC_API_ENABLE_SCHEDULER`
gates the APScheduler background thread the app factory starts
(design/08 Phase 4 task 3). It is ON for the served app and OFF in
:meth:`AppConfig.test_config`, so a test app never leaves a scheduler thread
behind.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

__all__ = ["AppConfig", "default_data_dir"]

# academic-api/src/app/config.py -> repo root (/os) is three levels up.
_REPO_ROOT = Path(__file__).resolve().parents[3]


def default_data_dir() -> Path:
    """Default data directory: `<repo>/data` (design/06 §6.3, `./data`)."""
    return _REPO_ROOT / "data"


def _env_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _sis_flags_from_env() -> tuple[bool, bool]:
    """SIS feature flags: reuse mffkit.sis.SisConfig if importable."""
    try:
        from mffkit.sis import SisConfig  # pyright: ignore[reportMissingTypeStubs] # noqa: PLC0415
    except ImportError:
        return (
            _env_bool("SIS_ENABLED", False),
            _env_bool("SIS_AUTOMATION", False),
        )
    sis = SisConfig.from_env()
    return (sis.SIS_ENABLED, sis.SIS_AUTOMATION)


@dataclass(frozen=True)
class AppConfig:
    """Frozen, environment-sourced application config (see module docstring).

    Fields:
    - ``data_dir`` — SQLite/data directory (design/06 §6.3).
    - ``bind``/``port``/``debug`` — network posture and Flask mode
      (design/06 §6.2).
    - ``session_secret``/``pin``/``totp_secret`` — secrets, env-sourced
      only, never committed (design/06 §6.6).
    - ``tailscale_only`` — posture flag reported by ``GET /admin/config``.
    - ``sis_enabled``/``sis_automation`` — SIS feature flags (design/01 §1.5).
    - ``enable_scheduler`` — start the APScheduler background scheduler with
      the app (design/08 Phase 4 task 3). Env override:
      ``ACADEMIC_API_ENABLE_SCHEDULER`` (``0``/``false``/``no``/``off``
      disables it). :meth:`test_config` turns it OFF: a background thread per
      test app would make the suite flaky and slow.
    - ``seed_study_courses`` — insert the personal default courses into an
      empty ``grades.db`` at boot. Env override: ``ACADEMIC_API_SEED_STUDY``
      (default ON for the served app). :meth:`test_config` turns it OFF so a
      test app starts with an empty ``courses`` table and the study tests
      seed explicitly.
    - ``fsrsx_enable_rt`` — enable fsrsx short-term/realtime ("same day")
      scheduling output in optimizer/session planning (design/02 §4). Env
      override: ``FSRSX_ENABLE_RT`` (default OFF).
    - ``fsrsx_interleave_with_siblings`` — ask fsrsx to spread sibling cards
      across a generated study session instead of clustering them (design/02
      §3). Env override: ``FSRSX_INTERLEAVE_WITH_SIBLINGS`` (default OFF).
    """

    data_dir: Path
    bind: str = "127.0.0.1"
    port: int = 8080
    debug: bool = False
    session_secret: str = ""
    pin: str = ""
    # Optional TOTP second factor (design/05 §5.2): base32 RFC 6238 secret,
    # empty => TOTP not required. Env-sourced like every secret (§6.6).
    totp_secret: str = ""
    tailscale_only: bool = True
    sis_enabled: bool = False
    sis_automation: bool = False
    # Lifecycle switch, not a feature flag: the app factory starts the
    # APScheduler background scheduler only when this is True.
    enable_scheduler: bool = True
    # Optional override for the math skill-tree YAML directory (design/09 §8).
    # Unset means "resolve the dev checkout / /app/skill-tree copy" — see
    # app.skills.resolve_tree_dir.
    skill_tree_dir: Path | None = None
    # Boot-time seed of the personal study courses. Disabled in tests so the
    # ``courses`` table starts empty there (see app.study.seed).
    seed_study_courses: bool = True
    # design/02 fsrsx extension flags. Both default OFF (safe defaults): the
    # optimizer keeps its current long-term-only behaviour until an operator
    # opts in, and tests never depend on the optional Rust bindings.
    fsrsx_enable_rt: bool = False
    fsrsx_interleave_with_siblings: bool = False

    # Explicit acknowledgement for presence mode (no PIN/TOTP). In production
    # deploys, set ACADEMIC_API_AUTH_MODE_ACK=presence when intentionally
    # relying on Tailscale-only app access.
    auth_mode_ack: str = ""

    @classmethod
    def from_env(cls) -> AppConfig:
        """Build config from `ACADEMIC_API_*` / feature-flag env vars."""
        sis_enabled, sis_automation = _sis_flags_from_env()
        return cls(
            data_dir=Path(os.environ.get("ACADEMIC_API_DATA_DIR") or default_data_dir()),
            bind=os.environ.get("ACADEMIC_API_BIND") or "127.0.0.1",
            port=int(os.environ.get("ACADEMIC_API_PORT") or "8080"),
            debug=_env_bool("ACADEMIC_API_DEBUG", False),
            # Empty defaults: the session secret and PIN are NOT required
            # in tests/dev; production supplies them via env/mounted files.
            session_secret=os.environ.get("ACADEMIC_API_SESSION_SECRET") or "",
            pin=os.environ.get("ACADEMIC_API_PIN") or "",
            totp_secret=os.environ.get("ACADEMIC_API_TOTP_SECRET") or "",
            tailscale_only=_env_bool("TAILSCALE_ONLY", True),
            sis_enabled=sis_enabled,
            sis_automation=sis_automation,
            # The served app runs the scheduled jobs (design/08 Phase 4 task
            # 3); operators can disable them without touching the code.
            enable_scheduler=_env_bool("ACADEMIC_API_ENABLE_SCHEDULER", True),
            # Skill-tree datasets: the image sets this to /app/skill-tree,
            # a dev checkout leaves it unset (resolved automatically).
            skill_tree_dir=(
                Path(os.environ["ACADEMIC_API_SKILL_TREE_DIR"])
                if os.environ.get("ACADEMIC_API_SKILL_TREE_DIR")
                else None
            ),
            seed_study_courses=_env_bool("ACADEMIC_API_SEED_STUDY", True),
            fsrsx_enable_rt=_env_bool("FSRSX_ENABLE_RT", False),
            fsrsx_interleave_with_siblings=_env_bool(
                "FSRSX_INTERLEAVE_WITH_SIBLINGS", False
            ),
            auth_mode_ack=(os.environ.get("ACADEMIC_API_AUTH_MODE_ACK") or "").strip().lower(),
        )

    @classmethod
    def test_config(
        cls,
        tmp_path: Path | str,
        *,
        fsrsx_enable_rt: bool = False,
        fsrsx_interleave_with_siblings: bool = False,
        auth_mode_ack: str = "",
    ) -> AppConfig:
        """Config rooted in a tmp dir for tests: debug on, no secrets.

        Data lives under ``tmp_path``; ``session_secret``/``pin`` stay empty
        (never required in tests, never hardcoded anywhere in the repo).
        The scheduler stays OFF: a background APScheduler thread per test app
        would make the suite flaky and slow. Course seeding is OFF too: tests
        that need the default courses seed them explicitly, and every other
        test sees an empty ``courses`` table. The fsrsx extension flags default
        to OFF and can be opted into explicitly by tests.
        """
        return cls(
            data_dir=Path(tmp_path),
            debug=True,
            tailscale_only=True,
            enable_scheduler=False,
            seed_study_courses=False,
            fsrsx_enable_rt=fsrsx_enable_rt,
            fsrsx_interleave_with_siblings=fsrsx_interleave_with_siblings,
            auth_mode_ack=auth_mode_ack,
        )

    @property
    def public_flags(self) -> dict[str, object]:
        """NON-SECRET feature flags / posture safe for `GET /admin/config`.

        Never includes `session_secret` or `pin` (design/05 §5.3:
        `/admin/config` is read-only for sensitive values).
        """
        return {
            "tailscale_only": self.tailscale_only,
            "sis_enabled": self.sis_enabled,
            "sis_automation": self.sis_automation,
            "fsrsx_enable_rt": self.fsrsx_enable_rt,
            "fsrsx_interleave_with_siblings": self.fsrsx_interleave_with_siblings,
            "auth_mode": "presence" if not (self.pin or self.totp_secret) else "gate",
            "auth_mode_ack": self.auth_mode_ack,
            "session_secret_configured": bool(self.session_secret),
        }
