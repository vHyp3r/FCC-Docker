#!/usr/bin/env bash
# Build the image and run the same smoke checks as .github/workflows/docker.yml.
#
#   bash docker/smoke.sh
#
# Apple Silicon:  DOCKER_DEFAULT_PLATFORM=linux/amd64 bash docker/smoke.sh
# Overrides:      FCC_SMOKE_IMAGE (default fcc:smoke), FCC_SMOKE_PORT (default 18082)
set -euo pipefail

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
image="${FCC_SMOKE_IMAGE:-fcc:smoke}"
name="fcc-smoke"
port="${FCC_SMOKE_PORT:-18082}"
data="$(mktemp -d)"

for tool in docker curl; do
  if ! command -v "$tool" >/dev/null; then
    echo "missing required tool: $tool" >&2
    exit 1
  fi
done

cleanup() {
  docker rm -f "$name" >/dev/null 2>&1 || true
  rm -rf "$data"
}
trap cleanup EXIT

echo "==> building $image"
docker build -t "$image" "$repo_root"

# The container drops privileges in its entrypoint, so `docker exec` (which
# starts as the image user, root) cannot observe it; run a command through
# the entrypoint instead.
echo "==> entrypoint drops privileges"
uid=$(docker run --rm --no-healthcheck "$image" id -u)
if [ "$uid" != "1000" ]; then
  echo "FAIL: entrypoint runs commands as uid $uid, expected 1000" >&2
  exit 1
fi
echo "ok: commands run as uid $uid"

echo "==> starting container"
cleanup
mkdir -p "$data/config"
docker run -d --name "$name" -p "$port:8082" \
  -e FCC_ALLOW_REMOTE_ADMIN=1 \
  -v "$data/config:/data" \
  "$image" >/dev/null

echo "==> waiting for /health"
i=0
while [ "$i" -lt 60 ]; do
  i=$((i + 1))
  state=$(docker inspect \
    --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}none{{end}}' "$name")
  if [ "$state" = "healthy" ]; then
    echo "ok: healthy after $((i * 3))s"
    break
  fi
  if [ "$i" -eq 60 ]; then
    echo "FAIL: health is $state" >&2
    docker logs "$name" || true
    exit 1
  fi
  sleep 3
done

host="192.168.1.50:$port"

echo "==> Admin UI from a LAN-style Host header"
admin=$(curl -s -o /dev/null -w '%{http_code}' \
  -H "Host: $host" "http://127.0.0.1:$port/admin")
if [ "$admin" != "200" ]; then
  echo "FAIL: /admin returned $admin, expected 200" >&2
  docker logs "$name" || true
  exit 1
fi
echo "ok: /admin 200"

echo "==> model list"
if ! curl -fsS "http://127.0.0.1:$port/v1/models?view=messages" | grep -q nvidia_nim; then
  echo "FAIL: /v1/models did not list nvidia_nim models" >&2
  exit 1
fi
echo "ok: /v1/models lists nvidia_nim models"

echo "==> cross-origin Admin request"
cross=$(curl -s -o /dev/null -w '%{http_code}' \
  -H "Host: $host" -H 'Origin: http://evil.example' \
  "http://127.0.0.1:$port/admin/api/status")
if [ "$cross" != "403" ]; then
  echo "FAIL: cross-origin /admin/api/status returned $cross, expected 403" >&2
  exit 1
fi
echo "ok: cross-origin request refused"

echo
echo "--- last container log lines ---"
docker logs "$name" 2>&1 | tail -n 10 || true
echo
echo "PASS: the image builds, starts and passes the workflow's smoke checks."
