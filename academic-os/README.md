# academic-os

**Purpose:** docker-compose (multi-service), env, secrets template, deployment manifests, integration tests.

**Current status:** Implemented at the repo root — `compose.yaml`, `compose.override.yaml`, `.env.example` and the GitLab CI/CD pipeline are in place (this directory currently holds only this README). Host-level go-live verification is still pending.

**Design docs:** See [../design/06-infrastructure.md](../design/06-infrastructure.md) for infrastructure/deployment details.

**Tech stack:** Docker Compose, systemd, GitLab CI over Tailscale SSH
