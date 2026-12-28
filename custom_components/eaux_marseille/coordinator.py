"""DataUpdateCoordinator for Eaux de Marseille."""

from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import (
    ConsumptionData,
    EauxDeMarseilleApiError,
    EauxDeMarseilleAuthError,
    EauxDeMarseilleClient,
)
from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

SCAN_INTERVAL = timedelta(hours=1)


class EauxDeMarseilleCoordinator(DataUpdateCoordinator[ConsumptionData]):
    """Coordinator that polls the Eaux de Marseille portal every hour."""

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, client: EauxDeMarseilleClient
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=SCAN_INTERVAL,
        )
        self.client = client

    async def _async_update_data(self) -> ConsumptionData:
        try:
            # fetch() logs in on demand: a rejected password surfaces here.
            return await self.client.fetch()
        except EauxDeMarseilleAuthError as err:
            # Triggers Home Assistant's reauth flow so the user can re-enter
            # their password without having to delete and recreate the entry.
            raise ConfigEntryAuthFailed(
                translation_domain=DOMAIN,
                translation_key="auth_failed",
                translation_placeholders={"error": self.client.redact(str(err))},
            ) from err
        except EauxDeMarseilleApiError as err:
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": self.client.redact(str(err))},
            ) from err
