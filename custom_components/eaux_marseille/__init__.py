"""Eaux de Marseille integration for Home Assistant."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.start import async_at_started
from homeassistant.helpers.typing import ConfigType

from ._client_factory import build_client
from ._migrate import async_migrate
from .api import EauxDeMarseilleClient, MeterInfo
from .const import CONF_CONTRACT_ID, DOMAIN
from .coordinator import EauxDeMarseilleCoordinator
from .services import async_register_services
from .statistics import async_import_historical_statistics

PLATFORMS: list[Platform] = [Platform.SENSOR]

# How often to re-run the historical statistics import after the initial
# one. The import is idempotent (the recorder upserts each point) and
# years the portal no longer revises are cached by the client, so a daily
# cadence is cheap: it lets a
# freshly-activated contract pick up its statistic within a day of the
# portal exposing data, and refreshes the current month on the Energy
# dashboard without needing a Home Assistant restart.
_STATS_REIMPORT_INTERVAL = timedelta(days=1)

# We are a config-entry-only integration: there is no YAML schema, the
# user configures us via the UI. Hassfest requires this declaration as
# soon as ``async_setup`` is defined (added when we registered services).
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


@dataclass
class EauxDeMarseilleData:
    """Runtime data attached to a config entry."""

    client: EauxDeMarseilleClient
    coordinator: EauxDeMarseilleCoordinator
    meter: MeterInfo


# Type alias for our typed config entries.
type EauxDeMarseilleConfigEntry = ConfigEntry[EauxDeMarseilleData]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register integration-wide services.

    Called once when Home Assistant first loads the integration component
    (independent of any config entry). The ``config`` argument is empty
    for config-flow-only integrations like this one.
    """
    async_register_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: EauxDeMarseilleConfigEntry) -> bool:
    """Set up Eaux de Marseille from a config entry."""
    client = build_client(entry)
    # Registered first: Home Assistant also runs it when the setup below fails,
    # and it retries a failed setup with a new client.
    entry.async_on_unload(client.close)

    coordinator = EauxDeMarseilleCoordinator(hass, client)
    await coordinator.async_config_entry_first_refresh()

    # The meter does not change between polls: read once, for the device info.
    entry.runtime_data = EauxDeMarseilleData(
        client=client, coordinator=coordinator, meter=await client.fetch_meter_info()
    )

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    # async_import_historical_statistics handles its own errors and
    # surfaces them as HA repair issues; no need to wrap a second time.
    # A background task of the entry: cancelled when the entry unloads, as
    # the client is closed then. Accepts any positional arg (hass / datetime)
    # so the same callback serves the HA-started helper and the daily timer.
    @callback
    def _start_import(*_: Any) -> None:
        entry.async_create_background_task(
            hass,
            async_import_historical_statistics(hass, client, entry.data[CONF_CONTRACT_ID]),
            "eaux_marseille statistics import",
        )

    entry.async_on_unload(async_at_started(hass, _start_import))

    # Refresh the statistics as soon as the coordinator sees a newer
    # reading, instead of waiting up to a day for the safety-net timer
    # below. The precise meter index advances whenever the portal delivers
    # new consumption (daily for communicating meters, ~monthly otherwise),
    # so it is a good "fresh data" marker. Seeded from the first refresh —
    # which the setup import above already covers — so we only fire on a
    # genuine advance (#41).
    last_imported_index = coordinator.data.index_precise_m3

    @callback
    def _reimport_on_new_data() -> None:
        nonlocal last_imported_index
        index = coordinator.data.index_precise_m3
        if index is None or index == last_imported_index:
            return
        last_imported_index = index
        _start_import()

    entry.async_on_unload(coordinator.async_add_listener(_reimport_on_new_data))

    # Daily safety net: re-run even when the index didn't move, so revised
    # past months still land and a fresh contract picks up its statistic
    # once the portal starts serving data — all without a restart. The
    # unsub is registered with the entry so the timer is cancelled on unload.
    entry.async_on_unload(async_track_time_interval(hass, _start_import, _STATS_REIMPORT_INTERVAL))

    return True


async def async_migrate_entry(hass: HomeAssistant, entry: EauxDeMarseilleConfigEntry) -> bool:
    """Migrate an entry created by an older version of the integration."""
    return await async_migrate(hass, entry)


async def async_unload_entry(hass: HomeAssistant, entry: EauxDeMarseilleConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok: bool = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    return unload_ok
