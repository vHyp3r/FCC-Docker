"""Start the FCC server, optionally serving the Admin UI to the LAN.

Upstream answers 403 to Admin requests from anything but loopback, and a
published container port always looks remote. ``FCC_ALLOW_REMOTE_ADMIN=1``
allows loopback and private/link-local clients instead; public addresses are
always refused, so reach Admin over the LAN or a VPN. ``0`` or unset keeps the
upstream behaviour.

The guard is replaced at runtime, leaving the application source untouched.
"""

import ipaddress
import os
import sys
from urllib.parse import urlsplit

from fastapi import HTTPException, Request

_ENABLED_VALUES = {"1", "true", "yes", "on"}
_DISABLED_VALUES = {"", "0", "false", "no", "off"}

# Tailscale and carrier NAT hand out 100.64.0.0/10, which ipaddress does not
# classify as private even though it is unroutable.
_CGNAT = ipaddress.ip_network("100.64.0.0/10")


def _is_private(host: str | None) -> bool:
    """Loopback, RFC1918, link-local, IPv6 ULA or CGNAT."""

    try:
        address = ipaddress.ip_address((host or "").strip())
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    if isinstance(address, ipaddress.IPv4Address) and address in _CGNAT:
        return True
    return address.is_private


def _same_origin(request: Request) -> bool:
    """Keep CSRF protection: an Origin, when sent, must match Host."""

    origin = request.headers.get("origin")
    if origin is None:
        return True
    try:
        parsed = urlsplit(origin)
    except ValueError:
        return False
    host = request.headers.get("host", "")
    return parsed.scheme in {"http", "https"} and parsed.netloc.lower() == host.lower()


def _guard(request: Request) -> None:
    client = request.client
    if not _is_private(client.host if client else None):
        raise HTTPException(status_code=403, detail="Admin UI is local-only")
    if not _same_origin(request):
        raise HTTPException(status_code=403, detail="Cross-origin Admin request")


def _install_guard() -> None:
    # Patch the shared module *before* anything imports the routers: the
    # code-session router captures the guard through Depends() at import time,
    # so patching it afterwards leaves those routes on the loopback-only
    # guard and the Admin UI's code pages answer 403 over the LAN.
    from free_claude_code.api import admin_security

    if not hasattr(admin_security, "require_loopback_admin"):
        print(
            "warning: free_claude_code.api.admin_security no longer defines "
            "require_loopback_admin; leaving the Admin UI loopback-only.",
            file=sys.stderr,
        )
        return

    admin_security.require_loopback_admin = _guard

    from free_claude_code.api import admin_routes, code_sessions_routes

    for module in (admin_routes, code_sessions_routes):
        # The admin routes call the guard directly, so keep their global in step.
        vars(module)["require_loopback_admin"] = _guard
    print("Admin UI remote access enabled for private clients.", file=sys.stderr)


def main() -> None:
    value = os.environ.get("FCC_ALLOW_REMOTE_ADMIN", "").strip().lower()
    if value in _ENABLED_VALUES:
        _install_guard()
    elif value not in _DISABLED_VALUES:
        raise SystemExit(
            "FCC_ALLOW_REMOTE_ADMIN accepts 1/true/yes/on to allow private "
            f"clients, or 0 to keep the Admin UI loopback-only (got {value!r})."
        )

    from free_claude_code.cli.entrypoints import serve

    serve()


if __name__ == "__main__":
    main()
