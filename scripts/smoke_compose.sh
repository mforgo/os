#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

docker compose up -d --build web
curl -fsS http://127.0.0.1:8081/api/v1/admin/health >/dev/null
curl -fsS http://127.0.0.1:8081/api/v1/admin/health/ready >/dev/null || true
echo "compose smoke ok"
