"""The container-only Admin guard in docker/fcc_launch.py."""

import importlib.util
import os
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[2]
LAUNCHER = ROOT / "docker" / "fcc_launch.py"


def load_launcher() -> ModuleType:
    spec = importlib.util.spec_from_file_location("fcc_launch_under_test", LAUNCHER)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize(
    ("host", "allowed"),
    [
        ("192.168.1.5", True),
        ("10.0.0.1", True),
        ("172.17.0.1", True),
        ("127.0.0.1", True),
        ("169.254.10.20", True),
        # Tailscale and carrier NAT: unroutable, but is_private is False.
        ("100.64.0.1", True),
        ("100.100.100.100", True),
        ("::ffff:100.64.0.1", True),
        ("::ffff:192.168.1.5", True),
        ("fd00::1", True),
        ("fe80::1", True),
        ("8.8.8.8", False),
        ("", False),
        (None, False),
    ],
)
def test_is_private_covers_the_documented_ranges(
    host: str | None, allowed: bool
) -> None:
    assert load_launcher()._is_private(host) is allowed


# The guard is installed before the server module is imported, so the check has
# to run in a fresh interpreter: a pytest process has already imported the
# routers, and that is exactly the ordering the bug depended on.
_INSTALL_SCRIPT = """
import importlib.util

spec = importlib.util.spec_from_file_location("launcher", "docker/fcc_launch.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
module._install_guard()

from free_claude_code.api import admin_routes, admin_security, code_sessions_routes

assert admin_security.require_loopback_admin is module._guard
assert admin_routes.require_loopback_admin is module._guard
assert code_sessions_routes.require_loopback_admin is module._guard
assert code_sessions_routes.router.dependencies[0].dependency is module._guard
"""


def test_install_guard_reaches_the_depends_bound_router() -> None:
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join([str(ROOT), str(ROOT / "src")])
    result = subprocess.run(
        [sys.executable, "-c", _INSTALL_SCRIPT],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
