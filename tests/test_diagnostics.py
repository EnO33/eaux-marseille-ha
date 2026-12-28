"""Tests for the diagnostics download.

These tests require a full Home Assistant environment and only run in CI.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir
from homeassistant.setup import async_setup_component

from custom_components.eaux_marseille.api import EauxDeMarseilleApiError
from custom_components.eaux_marseille.const import DOMAIN
from custom_components.eaux_marseille.diagnostics import async_get_config_entry_diagnostics
from custom_components.eaux_marseille.statistics import async_import_historical_statistics

from .conftest import (
    MOCK_CONTRACT_ID,
    MOCK_METER,
    MOCK_PASSWORD,
    MOCK_USERNAME,
    setup_loaded_entry,
)
from .harness import get_diagnostics_for_config_entry

pytestmark = pytest.mark.ha_required

# What Home Assistant's async_redact_data puts in place of a redacted value.
_REDACTED = "**REDACTED**"


@pytest.mark.usefixtures("enable_custom_integrations")
async def test_diagnostics_redact_identifiers(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry
) -> None:
    """Credentials, contract and meter serial never reach the diagnostics file."""
    await setup_loaded_entry(hass, mock_client, mock_config_entry)

    diagnostics = await async_get_config_entry_diagnostics(hass, mock_config_entry)

    assert diagnostics["entry"]["data"]["username"] == _REDACTED
    assert diagnostics["entry"]["data"]["password"] == _REDACTED
    assert diagnostics["entry"]["data"]["contract_id"] == _REDACTED
    assert diagnostics["meter"] == {
        "serial_number": _REDACTED,
        "reading_type": MOCK_METER.reading_type,
    }
    assert diagnostics["data"]["index_m3"] == 193.0
    dumped = repr(diagnostics)
    for secret in (MOCK_USERNAME, MOCK_PASSWORD, MOCK_CONTRACT_ID, MOCK_METER.serial_number):
        assert secret not in dumped


async def test_download_during_a_failed_import_hides_the_contract(
    recorder_mock,  # must come before enable_custom_integrations
    enable_custom_integrations,
    hass: HomeAssistant,
    hass_client,
    mock_client: MagicMock,
    mock_config_entry,
) -> None:
    """Home Assistant adds the repair issue ids to the file and never redacts them (#183)."""
    await async_setup_component(hass, "diagnostics", {})
    await setup_loaded_entry(hass, mock_client, mock_config_entry)
    mock_client.fetch_monthly_range.side_effect = EauxDeMarseilleApiError("portal down")
    assert not await async_import_historical_statistics(hass, mock_client, mock_config_entry)

    downloaded = await get_diagnostics_for_config_entry(hass, hass_client, mock_config_entry)

    assert MOCK_CONTRACT_ID not in repr(downloaded)
    # The part Home Assistant adds next to ours.
    issue_ids = [key[1] for key in ir.async_get(hass).issues if key[0] == DOMAIN]
    assert issue_ids
    assert not any(MOCK_CONTRACT_ID in issue_id for issue_id in issue_ids)
