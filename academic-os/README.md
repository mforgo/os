# academic-os

**Purpose:** docker-compose (multi-service), env, secrets template, deployment manifests, integration tests.

**Current status:** Phase 6 in progress — the orchestrator lives in the repo-root `compose.yaml` (api + jobs + web, loopback-published, secrets from `.env`); host-level rclone timers and logrotate remain Phase 6 checklist items.

**Design docs:** See [../design/06-infrastructure.md](../design/06-infrastructure.md) for infrastructure/deployment details.

**Tech stack:** Docker Compose, systemd, GitLab CI over Tailscale SSH
