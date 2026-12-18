"""A bystander: OpenMinion's read-only CLI opening an endpoint's A2A store from another process."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def a2actl_agents_list(root: Path, stale: int) -> subprocess.CompletedProcess:
    """Run `a2actl agents list` against <root>/a2a.db with the given stale-heartbeat limit."""
    config = root / "cfg.yaml"
    config.write_text(
        "version: 1\n"
        "storage:\n"
        f"  state: {{backend: sqlite, path: {root / 'a2a.db'}}}\n"
        f"  audit: {{backend: sqlite_rotated, root: {root / 'audit'}}}\n"
        f"artifacts: {{root: {root / 'art'}}}\n"
        f"recovery: {{stale_heartbeat_sec: {stale}}}\n"
    )
    a2actl = str(Path(sys.executable).parent / "a2actl")
    return subprocess.run([a2actl, "--config", str(config), "agents", "list"], capture_output=True, text=True)
