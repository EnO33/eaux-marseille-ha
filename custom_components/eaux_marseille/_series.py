"""Consumption points, from the portal's chart entries to a cumulative series."""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from typing import Any

from .const import PORTAL_TZ

# Consumption in m³ by start of period (UTC, on the hour). Keyed by date, so a
# reading returned by two yearly fetches counts once.
Points = dict[datetime, float]


def points_from_entries(entries: Iterable[dict[str, Any]]) -> Points:
    """Return the points of the chart ``entries``, without the unusable ones."""
    return dict(point for entry in entries if (point := _to_point(entry)) is not None)


def cumulate(points: Points) -> Iterator[tuple[datetime, float, float]]:
    """Yield ``(start, consumption, running sum)`` in chronological order.

    The portal serves the daily series newest-first: summing in that order
    would leave a cumulative total that decreases over time.
    """
    total = 0.0
    for start in sorted(points):
        total = round(total + points[start], 3)
        yield start, points[start], total


def _to_point(entry: dict[str, Any]) -> tuple[datetime, float] | None:
    """Convert a chart entry, or return ``None`` without a valid date and volume."""
    try:
        start = datetime.fromisoformat(entry["dateReleve"])
        consumption = round(float(entry["volumeConsoEnM3"]), 3)
    except (KeyError, TypeError, ValueError):
        return None
    if start.tzinfo is None:
        # Every source dates in portal time; should one ever drop the offset,
        # read it as Paris time, not the host's (#130).
        start = start.replace(tzinfo=PORTAL_TZ)
    # The recorder requires timestamps aligned to the hour.
    return start.astimezone(UTC).replace(minute=0, second=0, microsecond=0), consumption
