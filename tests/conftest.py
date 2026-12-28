"""Shared fixtures for Eaux de Marseille tests."""

from __future__ import annotations

import inspect
import sys
from datetime import UTC, date, datetime, tzinfo
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from aiohttp.client_reqrep import ClientResponse as _ClientResponse

# ------------------------------------------------------------------
# aioresponses compatibility shim for aiohttp >= 3.14.
#
# aiohttp 3.14 made ``stream_writer`` a required keyword argument of
# ``ClientResponse.__init__``. aioresponses (through 0.7.9, its latest
# release) does not pass it when building mocked responses, so every
# aioresponses-based test fails with
# "missing 1 required keyword-only argument: 'stream_writer'". We can't
# pin aiohttp down — Home Assistant requires 3.14.x — so we default it.
#
# aioresponses passes ``writer=None`` ("request already sent"), which is
# the branch where aiohttp only reads ``stream_writer.output_size``, so a
# tiny stub exposing that attribute is enough for a read-only mocked
# response. Guarded on the signature, so it is a no-op on older aiohttp.
# Remove once aioresponses ships an aiohttp-3.14 compatible release.
# ------------------------------------------------------------------
if "stream_writer" in inspect.signature(_ClientResponse.__init__).parameters:
    import aioresponses.core as _aioresponses_core

    _stub_stream_writer = SimpleNamespace(output_size=0)

    class _CompatClientResponse(_ClientResponse):
        def __init__(self, *args, **kwargs):
            kwargs.setdefault("stream_writer", _stub_stream_writer)
            super().__init__(*args, **kwargs)

    _aioresponses_core.ClientResponse = _CompatClientResponse

# ------------------------------------------------------------------
# Detect whether a real Home Assistant installation is available.
# When it is not (local dev on Windows), we stub the modules so that
# the API client can still be imported and tested standalone.
# CI (GitHub Actions) installs the real package along with its test
# package (see ``harness``).
# ------------------------------------------------------------------
try:
    from homeassistant.core import HomeAssistant  # noqa: F401

    HAS_HA = True
except (ImportError, ModuleNotFoundError):
    HAS_HA = False
    _ha = MagicMock()
    for mod in (
        "homeassistant",
        "homeassistant.config_entries",
        "homeassistant.const",
        "homeassistant.core",
        "homeassistant.exceptions",
        "homeassistant.components",
        "homeassistant.components.diagnostics",
        "homeassistant.components.sensor",
        "homeassistant.components.recorder",
        "homeassistant.components.recorder.models",
        "homeassistant.components.recorder.statistics",
        "homeassistant.components.recorder.tasks",
        "homeassistant.helpers",
        "homeassistant.helpers.device_registry",
        "homeassistant.helpers.entity_platform",
        "homeassistant.helpers.event",
        "homeassistant.helpers.service",
        "homeassistant.helpers.start",
        "homeassistant.helpers.typing",
        "homeassistant.helpers.update_coordinator",
        "homeassistant.data_entry_flow",
        "homeassistant.setup",
        "homeassistant.util",
        "homeassistant.util.dt",
        # Stubbed so HA-only test modules (skipped locally via the
        # ha_required marker) still import cleanly during collection.
        "pytest_homeassistant",
        "pytest_homeassistant.common",
        "pytest_homeassistant.components",
        "pytest_homeassistant.components.diagnostics",
        "voluptuous",
    ):
        sys.modules[mod] = _ha

from custom_components.eaux_marseille.api import (
    ConsumptionData,
    EauxDeMarseilleClient,
    MeterInfo,
)

MOCK_USERNAME = "user@example.com"
MOCK_PASSWORD = "s3cret"
MOCK_CONTRACT_ID = "1234567"

MOCK_CONFIG_ENTRY_DATA = {
    "provider": "sem",
    "username": MOCK_USERNAME,
    "password": MOCK_PASSWORD,
    "contract_id": MOCK_CONTRACT_ID,
}

MOCK_CONSUMPTION = ConsumptionData(
    index_m3=193.0,
    index_precise_m3=193.842,
    last_reading_m3=18.0,
    last_reading_litres=18000,
    last_reading_date=date(2026, 3, 5),
    last_reading_days=94,
    daily_average_m3=0.1915,
    previous_reading_m3=18.0,
    previous_reading_date=date(2025, 12, 1),
    current_month_m3=5.481,
    current_month_litres=5481,
    current_year_m3=18.443,
    total_readings=10,
)

MOCK_METER = MeterInfo(serial_number="I21LA123456", reading_type="TELE-RELEVEE")

MOCK_MONTHLY_ENTRIES = [
    {
        "dateReleve": "2024-07-15T00:00:00+02:00",
        "volumeConsoEnM3": 3.0,
        "volumeConsoEnLitres": 3000,
    },
    {
        "dateReleve": "2024-08-15T00:00:00+02:00",
        "volumeConsoEnM3": 4.5,
        "volumeConsoEnLitres": 4500,
    },
    {
        "dateReleve": "2024-09-15T00:00:00+02:00",
        "volumeConsoEnM3": 2.0,
        "volumeConsoEnLitres": 2000,
    },
]


def pytest_collection_modifyitems(config, items):
    """Skip tests marked ha_required when HA is not installed."""
    if HAS_HA:
        return
    skip_ha = pytest.mark.skip(reason="Requires Home Assistant (CI only)")
    for item in items:
        if "ha_required" in item.keywords:
            item.add_marker(skip_ha)


async def setup_loaded_entry(hass, mock_client: MagicMock, entry) -> None:
    """Bring the integration up to ``LOADED`` for ``entry``, backed by ``mock_client``."""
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
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()


@pytest.fixture
def mock_client() -> MagicMock:
    """Return a mocked EauxDeMarseilleClient with async methods."""
    client = MagicMock(spec=EauxDeMarseilleClient)
    client.authenticate = AsyncMock(return_value=None)
    client.check_contract = AsyncMock(return_value=None)
    client.fetch = AsyncMock(return_value=MOCK_CONSUMPTION)
    client.fetch_monthly_range = AsyncMock(return_value=MOCK_MONTHLY_ENTRIES)
    client.fetch_daily_range = AsyncMock(return_value=[])
    client.fetch_meter_info = AsyncMock(return_value=MOCK_METER)
    client.close = AsyncMock(return_value=None)
    client.redact.side_effect = lambda text: text.replace(MOCK_CONTRACT_ID, "**REDACTED**")
    return client


# 2027-01-01T00:30 in Europe/Paris, still 2026 in UTC.
NEW_YEAR_IN_PARIS_UTC = datetime(2026, 12, 31, 23, 30, tzinfo=UTC)


@pytest.fixture
def new_year_in_paris(monkeypatch: pytest.MonkeyPatch) -> None:
    """Freeze the clock behind ``const.portal_now`` at NEW_YEAR_IN_PARIS_UTC."""

    class _FrozenDatetime(datetime):
        @classmethod
        def now(cls, tz: tzinfo | None = None) -> datetime:
            return NEW_YEAR_IN_PARIS_UTC.astimezone(tz)

    monkeypatch.setattr("custom_components.eaux_marseille.const.datetime", _FrozenDatetime)


if HAS_HA:
    from homeassistant.const import CONF_PASSWORD, CONF_USERNAME

    from custom_components.eaux_marseille.const import (
        CONF_CONTRACT_ID,
        CONF_PROVIDER,
        DOMAIN,
    )

    from .harness import MockConfigEntry

    @pytest.fixture
    def mock_config_entry(hass):
        """Return a MockConfigEntry added to hass."""
        entry = MockConfigEntry(
            domain=DOMAIN,
            title=f"SEM {MOCK_CONTRACT_ID}",
            data={
                CONF_PROVIDER: "sem",
                CONF_USERNAME: MOCK_USERNAME,
                CONF_PASSWORD: MOCK_PASSWORD,
                CONF_CONTRACT_ID: MOCK_CONTRACT_ID,
            },
            unique_id=f"sem_{MOCK_CONTRACT_ID}",
        )
        entry.add_to_hass(hass)
        return entry
