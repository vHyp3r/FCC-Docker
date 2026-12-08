#
# Free Claude Code as a headless server container.
# Build:  docker build -t free-claude-code:latest .
# Run:    docker compose up -d
#

FROM node:26-slim AS node

# Must match requires-python in pyproject.toml: uv resolves the lock for that
# interpreter and UV_PYTHON_DOWNLOADS=never keeps it from fetching another.
FROM python:3.14.10-slim

# Upstream pins Python 3.14.10, so uv must use the base interpreter rather
# than downloading one.
ENV PYTHONUNBUFFERED=1 \
    PYTHONPATH=/app/src \
    PATH=/opt/venv/bin:$PATH \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_CACHE_DIR=/tmp/uv-cache \
    HOME=/data \
    FCC_OPEN_BROWSER=0

# Bump this arg to re-run the apt layer without touching the source: the
# weekly workflow passes the run id so a rebuild picks up Debian fixes that
# landed since the last one.
ARG APT_CACHE_BUST=0

# The base tag can lag behind Debian's security archive, so upgrade the
# packages it ships before adding ours: this pulls the trixie point-release
# fixes (openssl, zstd and whatever lands next) without pinning a new base
# digest by hand. libatomic1 is for the node binary copied below: Node 26
# links it and the slim base does not ship it, so without it `node --version`
# exits 127 and the npm layer fails.
RUN echo "apt layer cache bust: $APT_CACHE_BUST" \
    && apt-get update \
    && apt-get upgrade -y \
    && apt-get install -y --no-install-recommends \
        ca-certificates \
        git \
        gosu \
        libatomic1 \
        libstdc++6 \
        tini \
    && rm -rf /var/lib/apt/lists/*

# Node runtime for the bundled Claude Code, Codex and Copilot CLIs. The
# Copilot CLI must stay at COPILOT_CLI_VERSION in
# src/free_claude_code/providers/github_copilot/native_cli.py: the Admin UI's
# Connect flow refuses any other version, and npm's `latest` is already newer.
COPY --from=node /usr/local/bin/node /usr/local/bin/node
COPY --from=node /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/npm
RUN ln -s ../lib/node_modules/npm/bin/npm-cli.js /usr/local/bin/npm \
    && node --version \
    && npm --version \
    && npm install -g --allow-scripts=@anthropic-ai/claude-code \
        @openai/codex@0.174.0 @anthropic-ai/claude-code@2.1.337 \
        @github/copilot@1.0.83 \
    && claude --version \
    && codex --version \
    && copilot --version \
    && npm cache clean --force

COPY --from=ghcr.io/astral-sh/uv:0.13.13 /uv /uvx /bin/

WORKDIR /app
COPY pyproject.toml uv.lock ./
# The uv cache defaults to $HOME/.cache/uv, and HOME is /data, which the
# runtime bind-mounts over: without this the wheels ship in the layer as
# permanently unreachable bytes.
RUN uv sync --frozen --no-install-project --no-dev \
    && rm -rf /tmp/uv-cache

COPY LICENSE ./
COPY docker ./docker
COPY src ./src

RUN groupadd --gid 1000 fcc \
    && useradd --uid 1000 --gid 1000 --home-dir /data --shell /usr/sbin/nologin fcc \
    && mkdir -p /data /workspace \
    && chown -R 1000:1000 /data /workspace

EXPOSE 8082

# The entrypoint drops privileges, then runs this command.
CMD ["python", "/app/docker/fcc_launch.py"]

HEALTHCHECK --interval=30s --timeout=10s --start-period=45s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8082/health', timeout=5)"

ENTRYPOINT ["/usr/bin/tini", "--", "/app/docker/fcc_entrypoint.sh"]
