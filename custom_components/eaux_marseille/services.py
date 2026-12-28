"""Custom services for the Eaux de Marseille integration.

Two user-callable actions, registered once at integration load time:

* ``eaux_marseille.refresh`` — request an immediate coordinator poll for
  a given config entry, instead of waiting for the next 1-hour cycle.
* ``eaux_marseille.reimport_statistics`` — re-run the historical monthly
  statistics import for a given config entry. Useful after a failed
  import (a HA repair issue is raised in that case, see ``statistics``).

Both services take a single ``config_entry`` parameter. The HA UI renders
this via the ``ConfigEntrySelector``, so users pick the contract from a
dropdown rather than typing an entry id.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import voluptuous as vol
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.service import async_get_config_entry

from ._client_factory import build_client
from .const import CONF_CONTRACT_ID, DOMAIN
from .statistics import async_import_historical_statistics

if TYPE_CHECKING:
    from . import EauxDeMarseilleConfigEntry

_LOGGER = logging.getLogger(__name__)

SERVICE_REFRESH = "refresh"
SERVICE_REIMPORT_STATISTICS = "reimport_statistics"

ATTR_CONFIG_ENTRY = "config_entry"

_SCHEMA = vol.Schema({vol.Required(ATTR_CONFIG_ENTRY): str})


def _get_entry(call: ServiceCall) -> EauxDeMarseilleConfigEntry:
    """Return the loaded entry the call targets; raise a translated error otherwise."""
    return async_get_config_entry(call.hass, DOMAIN, call.data[ATTR_CONFIG_ENTRY])


@callback
def async_register_services(hass: HomeAssistant) -> None:
    """Register the Eaux de Marseille services.

    Idempotent: ``has_service`` short-circuits the second call so we can
    invoke this from ``async_setup`` (or any equivalent hook) without
    worrying about duplicate registration.
    """
    if hass.services.has_service(DOMAIN, SERVICE_REFRESH):
        return

    async def _async_refresh(call: ServiceCall) -> None:
        entry = _get_entry(call)
        _LOGGER.info("User-triggered refresh for entry %s", entry.entry_id)
        coordinator = entry.runtime_data.coordinator
        await coordinator.async_request_refresh()
        if not coordinator.last_update_success:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="refresh_failed",
                translation_placeholders={
                    "error": coordinator.client.redact(str(coordinator.last_exception))
                },
            )

    async def _async_reimport(call: ServiceCall) -> None:
        entry = _get_entry(call)
        _LOGGER.info("User-triggered statistics re-import for entry %s", entry.entry_id)
        # Use a fresh client so we don't disturb the coordinator's cached
        # session — re-importing a few years of history fires several
        # GETs and we don't want them to interleave with a regular poll.
        client = build_client(entry)
        try:
            imported = await async_import_historical_statistics(
                hass, client, entry.data[CONF_CONTRACT_ID]
            )
        finally:
            await client.close()
        if not imported:
            raise HomeAssistantError(
                translation_domain=DOMAIN, translation_key="statistics_import_failed"
            )

    hass.services.async_register(DOMAIN, SERVICE_REFRESH, _async_refresh, schema=_SCHEMA)
    hass.services.async_register(
        DOMAIN, SERVICE_REIMPORT_STATISTICS, _async_reimport, schema=_SCHEMA
    )
