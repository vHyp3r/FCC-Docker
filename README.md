# Free Claude Code on Docker / CasaOS

This image runs the Free Claude Code (FCC) server headless on your server. FCC
is a gateway: it exposes Anthropic Messages, OpenAI Chat Completions, OpenAI
Responses and Gemini endpoints on one port and forwards them to the provider
and model you pick. Coding agents (Claude Code, Codex, OpenCode, Cline, Aider,
…) then talk to FCC instead of a paid API.

"Free" means **provider free tiers**, not "no account anywhere". FCC does not
create keys for you. You need at least one key from a provider with a free
tier — [NVIDIA NIM](https://build.nvidia.com/settings/api-keys) is the default.
Limits are set by each provider and change over time.

## What the image includes

| Component | Why |
| --- | --- |
| FCC server (`fcc-server`) on port 8082 | The gateway + Admin UI |
| Python 3.14.10 + locked dependencies | Exact runtime from `uv.lock` |
| Claude Code CLI 2.1.337 | Run an agent in the container, or Telegram/Discord |
| Codex CLI 0.174.0 | Native browser Code sessions in the Admin UI |
| GitHub Copilot CLI 1.0.83 | The `Providers → GitHub Copilot → Connect` device login |
| `git`, `tini`, `gosu` | Agent workspaces, clean signals, non-root process |

## Pull and start (on the NAS, over SSH)

`.github/workflows/docker.yml` builds this image, starts the container and
checks `/health` and the Admin UI, then publishes it on every push to `main`
and every `v*` tag — to GHCR always, and to Docker Hub as well when the
repository has both Docker Hub secrets set (see [Docker Hub](#docker-hub)).

From GHCR, which is what the compose file uses by default:

```bash
git clone https://github.com/Alishahryar1/free-claude-code.git   # for docker-compose.yml
cd free-claude-code
docker pull ghcr.io/alishahryar1/free-claude-code:latest
docker compose up -d
docker compose logs -f      # wait for "Application startup complete"
```

Then open `http://<nas-ip>:8082/admin`.

Published tags: `latest` (default branch), `main`, `sha-<short>` for every
published build, and `vX.Y.Z` / `X.Y.Z` / `X.Y` for `v*` tags. Images are
built for `linux/amd64` only; both registries receive the same build. In a
fork, replace `alishahryar1/free-claude-code` with `<github-user>/<repo>`.

The first push creates a **private** GHCR package. Either make it public
(GitHub → your profile → **Packages** → the package named after the
repository, e.g. `fcc-docker` → **Package settings** → **Change visibility** →
Public), or sign the NAS in first:

```bash
echo "$GHCR_TOKEN" | docker login ghcr.io -u <github-user> --password-stdin
```

`GHCR_TOKEN` only needs the `read:packages` scope.

### Docker Hub

When the repository has both of these secrets, the same tags also go to Docker
Hub, whose image names need no registry prefix — the form CasaOS's image field
expects:

| Secret | Value |
| --- | --- |
| `DOCKERHUB_USERNAME` | Your Docker Hub account name |
| `DOCKERHUB_TOKEN` | Access token with **Read & Write** scope |

Without them the workflow publishes to GHCR only, and the image keeps its
`ghcr.io/` prefix.

The Docker Hub repository name defaults to the GitHub repository name, so a
fork of `FCC-Docker` publishes to `<dockerhub-user>/fcc-docker` and nothing
else needs configuring. If your Docker Hub repository is named differently,
add a repository **variable** (Settings → Secrets and variables → Actions →
**Variables**) `DOCKERHUB_REPOSITORY` holding just its name; the account comes
from `DOCKERHUB_USERNAME`.

```bash
git clone https://github.com/Alishahryar1/free-claude-code.git
cd free-claude-code
echo 'FCC_IMAGE=<dockerhub-user>/<dockerhub-repo>:latest' >> .env
# e.g. echo 'FCC_IMAGE=sp6k/fcc-docker:latest' >> .env
docker compose pull
docker compose up -d
```

`FCC_IMAGE` is what retargets the compose file; without it, `docker compose
pull` fetches the GHCR image. Check the repository is public (Docker Hub →
**Repositories** → the repo → visibility), or CasaOS will need credentials.

### Build it yourself instead

```bash
git clone https://github.com/Alishahryar1/free-claude-code.git
cd free-claude-code
docker compose up -d --build   # tags the result with the compose `image:`
```

Without a checkout:

```bash
docker build -t ghcr.io/alishahryar1/free-claude-code:latest \
  https://github.com/Alishahryar1/free-claude-code.git
```

Tag it as `<dockerhub-user>/<dockerhub-repo>:latest` instead to push it to
Docker Hub yourself.

### Test the image

`docker/smoke.sh` builds the image and runs the same checks the workflow does —
privilege drop, `/health`, the Admin UI from a LAN address, the `/v1/models`
list and the cross-origin refusal:

```bash
bash docker/smoke.sh
```

On Apple Silicon, run it as
`DOCKER_DEFAULT_PLATFORM=linux/amd64 bash docker/smoke.sh`.

## CasaOS

**Option A — CasaOS UI, using the published image.**

1. CasaOS → **+** → **Install a customized app**.
2. Image: `ghcr.io/alishahryar1/free-claude-code:latest`, or
   `<dockerhub-user>/<dockerhub-repo>:latest` when it is published on Docker
   Hub — CasaOS resolves bare names against Docker Hub, so no prefix is needed.
3. Port: host `8082` → container `8082`
4. Volumes:
   - `/DATA/AppData/fcc/config` → `/data`
   - `/DATA/AppData/fcc/workspace` → `/workspace`
5. Environment variables:
   - `FCC_ALLOW_REMOTE_ADMIN=1`
   - `FCC_OPEN_BROWSER=0`
   - `TZ=<your timezone>`
6. Install, then open `http://<nas-ip>:8082/admin`.

**Option B — CasaOS Compose import.** CasaOS can import this repo's
`docker-compose.yml`, but it does not build or pull for you. Pull the image
first: `docker pull ghcr.io/alishahryar1/free-claude-code:latest`, or, for
Docker Hub, `docker pull <dockerhub-user>/<dockerhub-repo>:latest` and change
the file's `image:` line to that name — the default `${FCC_IMAGE:-…}` is the
GHCR image — before importing.

The compose file already carries `x-casaos` metadata, so CasaOS shows the app
with an icon and opens `/admin` when you click it.

## First run: connect a free provider

1. Open `http://<nas-ip>:8082/admin`.
2. **Providers → NVIDIA NIM → Add key**, paste a key from
   [build.nvidia.com](https://build.nvidia.com/settings/api-keys), **Save**.
3. Leave `MODEL` at the default, or pick another model in the dropdown, then
   **Apply**.

Other free-tier options in the same catalog: **Groq**, **Google AI Studio
(Gemini)**, **Cerebras**, **OpenRouter** (`:free` models), **GitHub Copilot**
(if you already have a subscription), or a local **Ollama / LM Studio /
llama.cpp** server on your LAN.

Keys are stored in `/data/.fcc/.env` (mode 600). Back up the `config` volume.

## Point your agents at it

**From your laptop** (Claude Code, any OpenAI SDK, curl):

```bash
export ANTHROPIC_BASE_URL=http://<nas-ip>:8082
export ANTHROPIC_AUTH_TOKEN=freecc     # only checked if PROXY_AUTH_ENABLED=1
claude
```

```bash
curl http://<nas-ip>:8082/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"nvidia_nim/nvidia/nemotron-3-ultra-550b-a55b",
       "messages":[{"role":"user","content":"Hello"}]}'
```

**Inside the container** (bundled Claude Code, workspace at `/workspace`):

```bash
docker exec -it -w /workspace free-claude-code sh -lc \
  'ANTHROPIC_BASE_URL=http://127.0.0.1:8082 claude'
```

**Browser agent:** Admin → **Code sessions** → enter `/workspace` as the
folder (the native folder dialog cannot open in a container), pick a model and
start. This drives the bundled Codex CLI inside the container.

**Phone:** Admin → **Messaging**, set a Telegram or Discord bot token and an
allowed directory under `/workspace`. Messages run the bundled Claude Code CLI.

## Volumes

| Container path | Contents |
| --- | --- |
| `/data` | `~/.fcc`: managed config, API keys, SQLite databases, logs |
| `/workspace` | Files your agents read and write |

Set `FCC_DATA_DIR` (default `/DATA/AppData/fcc`) to move both on the host.

## Updating

```bash
docker compose pull
docker compose up -d
```

Pin a release instead of tracking `latest` by setting `FCC_IMAGE` in `.env`,
for example `ghcr.io/alishahryar1/free-claude-code:1.2.3` or
`<dockerhub-user>/<dockerhub-repo>:0.1.0`.

## Security

The FCC Admin UI has **no login**. Upstream serves it to loopback only; this
image adds `FCC_ALLOW_REMOTE_ADMIN` because a published port always looks
remote:

- `1` (default) — loopback plus private and link-local addresses (`10/8`,
  `172.16/12`, `192.168/16`, `100.64/10` used by CGNAT and Tailscale,
  `169.254/16`, …). Right for a trusted home LAN.
- `0` or unset — upstream behaviour: Admin returns `403 Admin UI is local-only`
  through the port mapping.

Public addresses are always refused; reach Admin over the LAN or a VPN
(Tailscale's `100.64/10` counts as private). Browser requests must still be
same-origin (the `Origin` header, when present, must match `Host`), so a
malicious web page cannot drive your Admin UI.

Keep port 8082 on your LAN. For the `/v1` API you can require a bearer token
with `PROXY_AUTH_ENABLED=1` and `ANTHROPIC_AUTH_TOKEN=<token>`; that does not
protect the Admin UI.

The container starts as root only to fix ownership of the mounted volumes, then
runs the server as UID/GID 1000. Override with `FCC_UID` / `FCC_GID` if your
NAS user differs.

## Troubleshooting

| Symptom | Cause / fix |
| --- | --- |
| `403 Admin UI is local-only` | `FCC_ALLOW_REMOTE_ADMIN` is `0`/unset |
| Admin loads, requests fail `401`/`5xx` | No provider key, or key rejected; check `docker compose logs -f` |
| `port is already in use` | Set `FCC_HOST_PORT` to a free port |
| `manifest unknown` or `denied` on pull | Image is private: `docker login ghcr.io` for GHCR, or make the GHCR package / Docker Hub repository public |
| Docker Hub push: `denied` / `insufficient_scope` | `DOCKERHUB_TOKEN` lacks **Read & Write**, `DOCKERHUB_USERNAME` is wrong, or the repository is not named `<user>/<github-repo>` (set the `DOCKERHUB_REPOSITORY` variable) |
| Container exits at start | `docker compose logs` — usually a volume permission or port clash |
| Agent cannot write files | Files in `/workspace` not owned by UID 1000 |
| Code sessions unavailable | Codex CLI missing from `PATH` (it is bundled) or no model selected |
| GitHub Copilot Connect fails asking for CLI 1.0.83 | FCC pins the CLI build its SDK was tested against, and npm's `@github/copilot@latest` is newer. Do not `npm install -g` inside the container — recreate it from the current image, which bundles 1.0.83; the login state itself persists in `/data` |
| `MODEL` rejected | Must be `provider/model-name`, e.g. `groq/llama-3.3-70b-versatile` |

## Image layout

```
/app/src              FCC source (imported via PYTHONPATH)
/opt/venv             locked dependencies from uv.lock
/app/docker           entrypoint + remote-admin shim
/data                 HOME, ~/.fcc config and state
/workspace            agent working directory
```
