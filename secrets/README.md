# Secrets Model

This directory holds **real secrets** for the Unified Academic OS. Nothing in
here (except this README and the `.gitignore` that protects it) is ever
committed to git.

## Rules

1. **Real secrets live only on the laptop.** They are stored as mode `600`
   files in this directory (or consumed via Docker secrets / GitLab CI/CD
   variables) — never in the repository, never in `.env` committed to git.
2. The tracked `.env.example` at the repo root contains **placeholders only**;
   the real `.env` is gitignored and copied/edited locally on the laptop.
3. GitLab CI/CD pipeline variables (masked + protected) are the only place CI
   secrets may live; see `.gitlab-ci.yml` header.
4. If a secret ever lands in git history, **rotate it immediately** and treat
   the old value as compromised.

Rationale and policy: `design/06-infrastructure.md` §6.6 (Secrets & Config)
and `design/07-operations.md` (operations/monitoring runbooks). Additional
security notes: `design/06-infrastructure.md` §6.9 ("secrets never in git").

## Expected secret artifacts (not tracked — created locally)

| Artifact | Where / mode | Purpose |
|---|---|---|
| `rclone.conf` | `secrets/rclone.conf`, mode `600` | rclone remote config for CESNET ownCloud; store the password **obscured** (`rclone obscure '...'` — see `design/04-sync-storage.md`), plaintext never written to disk here. Referenced as `RCLONE_REMOTE` (`cesnet`) in `.env.example`. |
| `SSH_PRIVATE_KEY` | mode `600` file here (e.g. `deploy_key`) **and/or** GitLab CI/CD variable `SSH_PRIVATE_KEY` | Deploy key used by CI to SSH into the laptop over Tailscale (`design/06-infrastructure.md` §6.4). Never commit the key material. |
| ReCodEx API token | value for `RECODEX_TOKEN` in the local `.env` (or a mode-`600` file) | UI-generated ReCodEx API token (`design/03-data-pipeline.md`). `RECODEX_TOKEN=<empty>` placeholder in `.env.example`. |
| SIS credentials *(optional)* | local `.env` / mode-`600` file | Only if the experimental SIS automation spike proceeds; keep `SIS_ENABLED=false` / `SIS_AUTOMATION=false` until then (`design/03-data-pipeline.md`). Never committed. |
| Flask session secret | `FLASK_SECRET_KEY` in the local `.env` | Flask session cookie signing key (`design/05-web-application.md`); generate with `python3 -c "import secrets; print(secrets.token_hex(32))"`. Placeholder in `.env.example`. |
| healthchecks.io UUIDs | `HEALTHCHECKS_*_UUID` in the local `.env` | Optional monitoring ping UUIDs (`design/07-operations.md` §7.2). Low sensitivity but still kept out of git. |

## CI variables (GitLab → Settings → CI/CD → Variables, masked)

- `SSH_PRIVATE_KEY` — deploy key (masked)
- `DEPLOY_USER` — SSH user on the laptop
- `LAPTOP_TS_IP` — Tailscale IP of the laptop

## Docker secrets

Where compose is used, mount secrets as files (e.g.
`/run/secrets/...`, mode `400`, owned by the service user) rather than baking
them into images or `environment:` blocks. See `design/06-infrastructure.md`
§6.3/§6.6.
