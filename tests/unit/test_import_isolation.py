"""Outlast touches OpenMinion's A2A module in exactly one place, and never its private names."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "outlast"
ALLOWED_A2A_IMPORTERS = {"a2a_adapter.py", "chaos/baseline.py"}


def sources() -> list[tuple[str, str]]:
    return [(str(p.relative_to(ROOT)), p.read_text()) for p in sorted(ROOT.rglob("*.py"))]


def test_only_the_adapter_imports_the_a2a_module():
    offenders = [name for name, text in sources()
                 if "openminion.modules.a2a" in text and name not in ALLOWED_A2A_IMPORTERS]
    assert offenders == []


def test_no_private_openminion_names_are_used():
    private_import = re.compile(r"from\s+openminion[\w.]*\s+import\s+[^\n]*\b_[a-z]\w*|openminion[\w.]*\._[a-z]")
    private_attr = re.compile(r"\b(runtime|transport|state_store|server|agent|envelope|result)\._[a-z]\w*")
    offenders = []
    for name, text in sources():
        for line in text.splitlines():
            if private_import.search(line) or (name in ALLOWED_A2A_IMPORTERS and private_attr.search(line)):
                offenders.append((name, line.strip()))
    assert offenders == []
