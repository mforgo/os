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

Life OS settings (design/10) are sourced from ``OS_*`` variables, keeping the
legacy ``ACADEMIC_API_*`` names untouched (D6): ``OS_JOURNAL_DIR``,
``OS_JOURNAL_WRITE_DIR``, ``OS_AGE_RECIPIENT``, ``OS_AGE_IDENTITY``,
``OS_SMTP_HOST``/``PORT``/``USER``/``PASSWORD`` and ``OS_NOTIFY_EMAIL``.
Secrets (SMTP password, age identity) are env-sourced only, never committed.

Ego Jinpachi (design/11) adds `OS_EGO_*`, `OS_GEMINI_*` and `OS_TELEGRAM_*`
settings. The Gemini key and Telegram bot token are secrets: env-sourced only,
never stored in the database and never returned by the API.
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

    # --- Life OS (design/10, D6: new config uses OS_* names) -------------
    # Filesystem vault is canonical for the Journal (D1). Reads come from
    # OS_JOURNAL_DIR; the app may only WRITE under OS_JOURNAL_WRITE_DIR (D3).
    journal_dir: Path | None = None
    journal_write_dir: Path | None = None
    # age encryption: a public recipient for backups, a private identity for
    # restore. Backups fail loudly when a recipient is required but missing.
    age_recipient: str = ""
    age_identity: str = ""
    # Email notification delivery (O6). All secret values are env-sourced.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    notify_email: str = ""
    # Medical records stay hidden by default (design/10 D8): encrypted export
    # delivery is not implemented yet, so the API 404s unless this flag is on.
    medical_enabled: bool = False
    # Optional step-up re-auth for sensitive endpoints (design/10 §10.27):
    # 0 (default) = off, N > 0 = money/body-medical requests need a login within
    # the last N minutes. Only meaningful in gate mode (PIN/TOTP configured);
    # presence mode has no app-level factor to step up and ignores this value.
    reauth_minutes: int = 0

    # --- Ego Jinpachi accountability agent (design/11) -------------------
    # Master switch. The API/jobs are also no-ops when the credentials below
    # are absent, so enabling this on a fresh install is harmless.
    ego_enabled: bool = True
    # Gemini brain (secret key env-only). Empty key => deterministic fallback
    # voice, never a crash and never an outbound request.
    gemini_api_key: str = ""
    gemini_model: str = "gemini-2.5-flash"
    # Telegram transport (bot token is a secret; chat id identifies the
    # private chat Ego is allowed to message).
    telegram_bot_token: str = ""
    telegram_chat_id: str = ""
    # Voice: 'full' (Ego Jinpachi), 'firm', 'supportive' (design/11 §11.4).
    ego_tone: str = "full"
    # Minimum minutes between automatic nudges; quiet hours suppress auto
    # nudges entirely (manual triggers still work).
    ego_min_gap_minutes: int = 120
    ego_quiet_start: str = "23:00"
    ego_quiet_end: str = "07:00"
    ego_daily_brief: bool = True

    def __post_init__(self) -> None:
        """Medical records need an age recipient before they can be enabled (D8).

        Encrypted export delivery is not implemented yet; enabling medical
        without a recipient would create data that cannot be backed up safely.
        Fail at config load rather than silently exposing an unrecoverable store.
        """
        if self.medical_enabled and not self.age_recipient.strip():
            raise ValueError(
                "OS_MEDICAL_ENABLED=1 requires OS_AGE_RECIPIENT for encrypted backups"
            )
        if self.reauth_minutes < 0 or self.reauth_minutes > 1440:
            raise ValueError("OS_REAUTH_MINUTES must be 0 (off) or 1..1440")
        if self.ego_tone not in ("full", "firm", "supportive"):
            raise ValueError("OS_EGO_TONE must be full, firm or supportive")
        if self.ego_min_gap_minutes < 0 or self.ego_min_gap_minutes > 1440:
            raise ValueError("OS_EGO_MIN_GAP_MINUTES must be 0..1440")
        for name, value in (
            ("OS_EGO_QUIET_START", self.ego_quiet_start),
            ("OS_EGO_QUIET_END", self.ego_quiet_end),
        ):
            try:
                hour_s, minute_s = value.split(":", 1)
                hour, minute = int(hour_s), int(minute_s)
            except (ValueError, AttributeError):
                raise ValueError(f"{name} must be HH:MM") from None
            if not (0 <= hour <= 23 and 0 <= minute <= 59):
                raise ValueError(f"{name} must be HH:MM")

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
            journal_dir=(
                Path(os.environ["OS_JOURNAL_DIR"])
                if os.environ.get("OS_JOURNAL_DIR")
                else None
            ),
            journal_write_dir=(
                Path(os.environ["OS_JOURNAL_WRITE_DIR"])
                if os.environ.get("OS_JOURNAL_WRITE_DIR")
                else None
            ),
            age_recipient=os.environ.get("OS_AGE_RECIPIENT", "").strip(),
            age_identity=os.environ.get("OS_AGE_IDENTITY", "").strip(),
            smtp_host=os.environ.get("OS_SMTP_HOST", "").strip(),
            smtp_port=int(os.environ.get("OS_SMTP_PORT") or "587"),
            smtp_user=os.environ.get("OS_SMTP_USER", "").strip(),
            smtp_password=os.environ.get("OS_SMTP_PASSWORD", ""),
            notify_email=os.environ.get("OS_NOTIFY_EMAIL", "").strip(),
            medical_enabled=_env_bool("OS_MEDICAL_ENABLED", False),
            reauth_minutes=int(os.environ.get("OS_REAUTH_MINUTES") or "0"),
            ego_enabled=_env_bool("OS_EGO_ENABLED", True),
            gemini_api_key=os.environ.get("OS_GEMINI_API_KEY", "").strip(),
            gemini_model=(
                os.environ.get("OS_GEMINI_MODEL", "").strip() or "gemini-2.5-flash"
            ),
            telegram_bot_token=os.environ.get("OS_TELEGRAM_BOT_TOKEN", "").strip(),
            telegram_chat_id=os.environ.get("OS_TELEGRAM_CHAT_ID", "").strip(),
            ego_tone=(os.environ.get("OS_EGO_TONE", "").strip().lower() or "full"),
            ego_min_gap_minutes=int(os.environ.get("OS_EGO_MIN_GAP_MINUTES") or "120"),
            ego_quiet_start=(
                os.environ.get("OS_EGO_QUIET_START", "").strip() or "23:00"
            ),
            ego_quiet_end=os.environ.get("OS_EGO_QUIET_END", "").strip() or "07:00",
            ego_daily_brief=_env_bool("OS_EGO_DAILY_BRIEF", True),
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
            "medical_enabled": self.medical_enabled,
            "reauth_minutes": self.reauth_minutes,
            "ego_enabled": self.ego_enabled,
            "ego_tone": self.ego_tone,
            "ego_daily_brief": self.ego_daily_brief,
            "gemini_configured": bool(self.gemini_api_key),
            "telegram_configured": bool(
                self.telegram_bot_token and self.telegram_chat_id
            ),
        }
