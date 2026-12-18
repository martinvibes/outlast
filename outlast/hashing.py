"""One canonical form for job input, so both machines compute the same digest."""

from __future__ import annotations

import hashlib
import json
from typing import Any


def canonical_json(value: Any) -> str:
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )


def input_sha256(method: str, input: dict) -> str:
    text = canonical_json({"input": input, "method": method})
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
