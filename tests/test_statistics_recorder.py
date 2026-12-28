"""The statistics import against a real recorder.

These tests require a full Home Assistant environment and only run in CI.
"""

from __future__ import annotations

from datetime import datetime
from unittest.mock import MagicMock

import pytest
from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.statistics import statistics_during_period
from homeassistant.components.recorder.tasks import SynchronizeTask
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from custom_components.eaux_marseille.api import EauxDeMarseilleApiError
from custom_components.eaux_marseille.const import DOMAIN, PORTAL_TZ, portal_now
from custom_components.eaux_marseille.statistics import (
    async_import_historical_statistics,
    daily_statistic_id,
)

from .conftest import MOCK_CONTRACT_ID

pytestmark = [pytest.mark.ha_required, pytest.mark.usefixtures("recorder_mock")]

_MONTHLY_ID = f"{DOMAIN}:monthly_consumption_{MOCK_CONTRACT_ID}"


def _year_entries(year: int) -> list[dict]:
    """10 m³ in January and 5 m³ in December."""
    return [
        {"dateReleve": f"{year}-01-01T00:00:00+01:00", "volumeConsoEnM3": 10.0},
        {"dateReleve": f"{year}-12-01T00:00:00+01:00", "volumeConsoEnM3": 5.0},
    ]


def _without(missing: int, outcome: Exception | list):
    """Every year answers, but ``missing`` raises or returns ``outcome``."""

    def _side_effect(year: int) -> list[dict]:
        if year != missing:
            return _year_entries(year)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    return _side_effect


async def _import_and_read(
    hass: HomeAssistant, client: MagicMock, entry: ConfigEntry, statistic_id: str
) -> list:
    assert await async_import_historical_statistics(hass, client, entry)
    instance = get_instance(hass)
    # Queue the barrier unconditionally: async_block_till_done returns at once
    # while the recorder is still writing the last task of its queue.
    written = hass.loop.create_future()
    instance.queue_task(SynchronizeTask(written))
    await written
    rows = await instance.async_add_executor_job(
        statistics_during_period,
        hass,
        datetime(2024, 1, 1, tzinfo=PORTAL_TZ),
        None,
        {statistic_id},
        "hour",
        None,
        {"state", "sum"},
    )
    return [(row["start"], row["state"], row["sum"]) for row in rows.get(statistic_id, [])]


@pytest.mark.parametrize("missing", [2024, portal_now().year - 1, portal_now().year])
@pytest.mark.parametrize(
    "outcome", [EauxDeMarseilleApiError("portal down"), []], ids=["failed", "empty"]
)
@pytest.mark.parametrize(
    ("fetcher", "statistic_id"),
    [
        ("fetch_monthly_range", _MONTHLY_ID),
        ("fetch_daily_range", daily_statistic_id(MOCK_CONTRACT_ID)),
    ],
    ids=["monthly", "daily"],
)
async def test_missing_year_leaves_the_series_intact(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry,
    fetcher: str,
    statistic_id: str,
    outcome: Exception | list,
    missing: int,
) -> None:
    """A year the portal stops serving keeps its points and its share of the sums (#170)."""
    fetch = getattr(mock_client, fetcher)
    fetch.side_effect = _year_entries
    complete = await _import_and_read(hass, mock_client, mock_config_entry, statistic_id)
    assert complete[-1][2] == 15.0 * (portal_now().year - 2023)

    fetch.side_effect = _without(missing, outcome)
    assert await _import_and_read(hass, mock_client, mock_config_entry, statistic_id) == complete


async def test_year_never_recorded_is_skipped(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry
) -> None:
    """A year the portal rejects from the start (before the contract) is no obstacle."""
    mock_client.fetch_monthly_range.side_effect = _without(2024, EauxDeMarseilleApiError("400"))

    rows = await _import_and_read(hass, mock_client, mock_config_entry, _MONTHLY_ID)

    assert rows[0][1:] == (10.0, 10.0)
    assert rows[-1][2] == 15.0 * (portal_now().year - 2024)
