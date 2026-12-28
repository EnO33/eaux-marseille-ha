"""Consumption points and their cumulative series."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest

from custom_components.eaux_marseille._series import cumulate, points_from_entries

_MIDNIGHT_IN_PARIS = datetime(2026, 9, 18, 22, tzinfo=UTC)


@pytest.mark.parametrize(
    "date",
    ["2026-09-19T00:00:00", "2026-09-19T00:00:00+02:00"],
    ids=["naive", "aware"],
)
def test_point_starts_at_portal_midnight_whatever_the_host_zone(date: str) -> None:
    """A date without offset is Paris time, not the host's (CI runs in UTC) (#130)."""
    points = points_from_entries([{"dateReleve": date, "volumeConsoEnM3": 1.0}])
    assert points == {_MIDNIGHT_IN_PARIS: 1.0}


@pytest.mark.parametrize(
    "entry",
    [
        {},
        {"dateReleve": None, "volumeConsoEnM3": 1.0},
        {"dateReleve": "soon", "volumeConsoEnM3": 1.0},
        {"dateReleve": "2026-09-19T00:00:00+02:00", "volumeConsoEnM3": None},
        {"dateReleve": "2026-09-19T00:00:00+02:00", "volumeConsoEnM3": "n/a"},
    ],
    ids=["empty", "null-date", "bad-date", "null-volume", "bad-volume"],
)
def test_unusable_entry_is_skipped(entry: dict[str, Any]) -> None:
    """One malformed row does not cost the rest of the series."""
    good = {"dateReleve": "2026-09-19T00:00:00+02:00", "volumeConsoEnM3": 2.0}
    assert points_from_entries([entry, good]) == {_MIDNIGHT_IN_PARIS: 2.0}


def test_cumulate_sums_in_chronological_order() -> None:
    early, late = datetime(2026, 1, 1, tzinfo=UTC), datetime(2026, 1, 2, tzinfo=UTC)
    assert list(cumulate({late: 0.2, early: 0.1})) == [(early, 0.1, 0.1), (late, 0.2, 0.3)]
