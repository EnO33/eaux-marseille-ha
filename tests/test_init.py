"""Tests for the Eaux de Marseille integration setup.

These tests require a full Home Assistant environment and only run in CI.
"""

from __future__ import annotations

import asyncio
from dataclasses import replace
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import EVENT_HOMEASSISTANT_STARTED
from homeassistant.core import CoreState, HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.eaux_marseille import EauxDeMarseilleData
from custom_components.eaux_marseille.api import (
    EauxDeMarseilleApiError,
    EauxDeMarseilleAuthError,
    EauxDeMarseilleError,
)

from .conftest import MOCK_CONSUMPTION
from .harness import async_fire_time_changed

pytestmark = [pytest.mark.ha_required, pytest.mark.usefixtures("enable_custom_integrations")]


async def test_setup_entry(hass: HomeAssistant, mock_client: MagicMock, mock_config_entry) -> None:
    """Integration sets up correctly from a config entry."""
    with (
        patch(
            "custom_components.eaux_marseille._client_factory.EauxDeMarseilleClient",
            return_value=mock_client,
        ),
        patch(
            "custom_components.eaux_marseille.coordinator.EauxDeMarseilleCoordinator._async_update_data",
            return_value=MOCK_CONSUMPTION,
        ),
        patch(
            "custom_components.eaux_marseille.async_import_historical_statistics",
        ),
    ):
        result = await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()

    assert result is True
    assert isinstance(mock_config_entry.runtime_data, EauxDeMarseilleData)
    assert mock_config_entry.runtime_data.client is not None
    assert mock_config_entry.runtime_data.coordinator is not None
    # Home Assistant ran the 1.1 -> 1.2 migration before the setup (#130).
    assert mock_config_entry.minor_version == 2


async def test_unload_entry(hass: HomeAssistant, mock_client: MagicMock, mock_config_entry) -> None:
    """Integration unloads correctly."""
    with (
        patch(
            "custom_components.eaux_marseille._client_factory.EauxDeMarseilleClient",
            return_value=mock_client,
        ),
        patch(
            "custom_components.eaux_marseille.coordinator.EauxDeMarseilleCoordinator._async_update_data",
            return_value=MOCK_CONSUMPTION,
        ),
        patch(
            "custom_components.eaux_marseille.async_import_historical_statistics",
        ),
    ):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()

        result = await hass.config_entries.async_unload(mock_config_entry.entry_id)
        await hass.async_block_till_done()

    assert result is True
    mock_client.close.assert_called()


async def test_statistics_reimported_daily(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry
) -> None:
    """The historical statistics import re-runs on a daily timer.

    Regression for the Energy-dashboard gap (#30): a fresh contract that
    had no data at setup time never got its monthly statistic because the
    import only ran once. It must now re-run on a daily cadence.
    """
    mock_import = AsyncMock()
    with (
        patch(
            "custom_components.eaux_marseille._client_factory.EauxDeMarseilleClient",
            return_value=mock_client,
        ),
        patch(
            "custom_components.eaux_marseille.coordinator.EauxDeMarseilleCoordinator._async_update_data",
            return_value=MOCK_CONSUMPTION,
        ),
        patch(
            "custom_components.eaux_marseille.async_import_historical_statistics",
            new=mock_import,
        ),
    ):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)

        # One import at setup.
        assert mock_import.await_count == 1

        # Advance time past the daily interval — the tracker fires again.
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(days=1, minutes=1))
        await hass.async_block_till_done(wait_background_tasks=True)
        assert mock_import.await_count == 2

        # And again the next day.
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(days=2, minutes=2))
        await hass.async_block_till_done(wait_background_tasks=True)
        assert mock_import.await_count == 3


async def test_statistics_reimported_on_new_data(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry
) -> None:
    """Statistics re-import as soon as the coordinator sees a newer index (#41).

    The precise meter index advances when the portal delivers new
    consumption, so the import should follow immediately instead of
    waiting for the daily timer. An unchanged index must not trigger a
    redundant import.
    """
    mock_import = AsyncMock()
    with (
        patch(
            "custom_components.eaux_marseille._client_factory.EauxDeMarseilleClient",
            return_value=mock_client,
        ),
        patch(
            "custom_components.eaux_marseille.coordinator.EauxDeMarseilleCoordinator._async_update_data",
            return_value=MOCK_CONSUMPTION,
        ),
        patch(
            "custom_components.eaux_marseille.async_import_historical_statistics",
            new=mock_import,
        ),
    ):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
        assert mock_import.await_count == 1  # one import at setup

        coordinator = mock_config_entry.runtime_data.coordinator

        # Same index on the next poll -> no redundant import.
        coordinator.async_set_updated_data(MOCK_CONSUMPTION)
        await hass.async_block_till_done(wait_background_tasks=True)
        assert mock_import.await_count == 1

        # A fresher reading -> an immediate re-import.
        fresher = replace(MOCK_CONSUMPTION, index_precise_m3=999.0)
        coordinator.async_set_updated_data(fresher)
        await hass.async_block_till_done(wait_background_tasks=True)
        assert mock_import.await_count == 2


async def test_daily_reimport_timer_cancelled_on_unload(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry
) -> None:
    """Unloading the entry stops the daily re-import timer (no leak)."""
    mock_import = AsyncMock()
    with (
        patch(
            "custom_components.eaux_marseille._client_factory.EauxDeMarseilleClient",
            return_value=mock_client,
        ),
        patch(
            "custom_components.eaux_marseille.coordinator.EauxDeMarseilleCoordinator._async_update_data",
            return_value=MOCK_CONSUMPTION,
        ),
        patch(
            "custom_components.eaux_marseille.async_import_historical_statistics",
            new=mock_import,
        ),
    ):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
        await hass.config_entries.async_unload(mock_config_entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)

        count_at_unload = mock_import.await_count

        # Fire a time change well past the interval — the timer must be
        # gone, so the import count stays put.
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(days=1, minutes=1))
        await hass.async_block_till_done(wait_background_tasks=True)
        assert mock_import.await_count == count_at_unload


async def _load(hass: HomeAssistant, mock_client: MagicMock, entry) -> None:
    """Load ``entry`` on ``mock_client``; the caller patches the statistics import."""
    with patch(
        "custom_components.eaux_marseille._client_factory.EauxDeMarseilleClient",
        return_value=mock_client,
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED


@pytest.mark.parametrize(
    ("error", "state"),
    [
        (EauxDeMarseilleApiError("portal down"), ConfigEntryState.SETUP_RETRY),
        (EauxDeMarseilleAuthError("rejected"), ConfigEntryState.SETUP_ERROR),
    ],
    ids=["outage", "bad-credentials"],
)
async def test_failed_setup_closes_the_client(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry,
    error: EauxDeMarseilleError,
    state: ConfigEntryState,
) -> None:
    """A setup that fails leaves no HTTP session open: the retry builds a new client (#171)."""
    mock_client.fetch.side_effect = error
    with patch(
        "custom_components.eaux_marseille._client_factory.EauxDeMarseilleClient",
        return_value=mock_client,
    ):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)
        await hass.async_block_till_done()

    assert mock_config_entry.state is state
    mock_client.close.assert_awaited_once()


async def test_unload_cancels_a_running_import(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry
) -> None:
    """An import still running at unload is cancelled, not left on a closed session (#171)."""
    started, cancelled = asyncio.Event(), asyncio.Event()

    async def _endless_import(*_) -> None:
        started.set()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            cancelled.set()
            raise

    with patch(
        "custom_components.eaux_marseille.async_import_historical_statistics", new=_endless_import
    ):
        await _load(hass, mock_client, mock_config_entry)
        await asyncio.wait_for(started.wait(), 1)
        assert await hass.config_entries.async_unload(mock_config_entry.entry_id)

    assert cancelled.is_set()


async def test_no_import_when_unloaded_before_home_assistant_started(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry
) -> None:
    """The import waits for Home Assistant to start, and the wait ends with the entry (#171)."""
    hass.set_state(CoreState.starting)
    mock_import = AsyncMock()
    with patch(
        "custom_components.eaux_marseille.async_import_historical_statistics", new=mock_import
    ):
        await _load(hass, mock_client, mock_config_entry)
        mock_import.assert_not_called()
        await hass.config_entries.async_unload(mock_config_entry.entry_id)

        hass.set_state(CoreState.running)
        hass.bus.async_fire(EVENT_HOMEASSISTANT_STARTED)
        await hass.async_block_till_done(wait_background_tasks=True)

    mock_import.assert_not_called()
