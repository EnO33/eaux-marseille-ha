"""Reading JSON payloads whose fields can be null or of an unexpected type.

``dict.get(key, default)`` only covers a missing key: the portals also send
the key with a ``null`` value, which then fails on the next access (#173).
"""

from __future__ import annotations

import math
from typing import Any


def mapping(value: Any) -> dict[str, Any]:
    """``value`` if it is a JSON object, else ``{}``."""
    return value if isinstance(value, dict) else {}


def rows(value: Any) -> list[dict[str, Any]]:
    """The JSON objects of the list ``value``, else ``[]``."""
    return [row for row in value if isinstance(row, dict)] if isinstance(value, list) else []


def number(value: Any) -> float | None:
    """``value`` as a finite number, else ``None``. An ``int`` stays an ``int``."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    try:
        parsed = float(value)
    except (TypeError, ValueError):
        return None
    return parsed if math.isfinite(parsed) else None
