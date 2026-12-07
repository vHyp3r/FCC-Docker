#!/usr/bin/env bash
# Prepare the data volume, drop privileges, then run the command (the FCC
# server by default, or whatever `docker run <image> <command>` asks for).
set -euo pipefail

export HOME="${HOME:-/data}"
FCC_UID="${FCC_UID:-1000}"
FCC_GID="${FCC_GID:-1000}"

mkdir -p "$HOME" /workspace

if [ "$(id -u)" -eq 0 ]; then
  chown -R "$FCC_UID:$FCC_GID" "$HOME"
  # Only the mount point: walking a large workspace on every start is wasteful.
  chown "$FCC_UID:$FCC_GID" /workspace 2>/dev/null || true
  exec gosu "$FCC_UID:$FCC_GID" "$0" "$@"
fi

exec "$@"
