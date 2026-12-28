"""Tests for the Eaux de Marseille sensor platform.

These tests require a full Home Assistant environment and only run in CI.
"""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.const import UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er

from custom_components.eaux_marseille._sensor_descriptions import SENSOR_DESCRIPTIONS
from custom_components.eaux_marseille.api import MeterInfo

from .conftest import MOCK_CONSUMPTION, MOCK_CONTRACT_ID, MOCK_METER, setup_loaded_entry

pytestmark = [pytest.mark.ha_required, pytest.mark.usefixtures("enable_custom_integrations")]


async def test_sensors_created(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry
) -> None:
    """All expected sensors are created on setup."""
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

    registry = er.async_get(hass)
    entries = er.async_entries_for_config_entry(registry, mock_config_entry.entry_id)

    expected_keys = {
        "current_month_m3",
        "current_month_litres",
        "current_year_m3",
        "index_m3",
        "index_precise_m3",
        "daily_average_m3",
        "last_reading_m3",
        "last_reading_litres",
        "last_reading_date",
        "last_reading_days",
        "previous_reading_m3",
        "previous_reading_date",
        "total_readings",
    }

    created_keys = {e.unique_id.removeprefix(f"{MOCK_CONTRACT_ID}_") for e in entries}
    assert expected_keys == created_keys

    # The device name comes from the "device.contract" translation.
    devices = dr.async_entries_for_config_entry(dr.async_get(hass), mock_config_entry.entry_id)
    assert [device.name for device in devices] == [
        f"Eaux de Marseille - Contract {MOCK_CONTRACT_ID}"
    ]


@pytest.mark.parametrize(
    ("meter", "model"),
    [
        (MOCK_METER, "Smart water meter"),
        (MeterInfo(serial_number="I21LA123456", reading_type="RELEVE MANUELLE"), "Water meter"),
        (MeterInfo(reading_type="tele-relevee"), "Smart water meter"),
        (MeterInfo(), None),
    ],
    ids=["smart", "unknown-type", "lowercase-type", "not-described"],
)
async def test_device_meter_info(
    hass: HomeAssistant,
    mock_client: MagicMock,
    mock_config_entry,
    meter: MeterInfo,
    model: str | None,
) -> None:
    """The device's model and serial come from the portal's subscription detail (#128)."""
    mock_client.fetch_meter_info.return_value = meter
    await setup_loaded_entry(hass, mock_client, mock_config_entry)

    devices = dr.async_entries_for_config_entry(dr.async_get(hass), mock_config_entry.entry_id)
    assert [(device.model, device.serial_number) for device in devices] == [
        (model, meter.serial_number)
    ]


async def test_sensor_values(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry
) -> None:
    """Sensor states reflect the consumption data."""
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

    registry = er.async_get(hass)
    entries = er.async_entries_for_config_entry(registry, mock_config_entry.entry_id)

    # Find the current_month_m3 entity
    month_entity = next(e for e in entries if e.unique_id == f"{MOCK_CONTRACT_ID}_current_month_m3")
    state = hass.states.get(month_entity.entity_id)
    assert state is not None
    assert float(state.state) == 5.481

    # Find the index entity
    index_entity = next(e for e in entries if e.unique_id == f"{MOCK_CONTRACT_ID}_index_m3")
    state = hass.states.get(index_entity.entity_id)
    assert state is not None
    assert float(state.state) == 193.0

    # Find the precise index entity (from the monthly endpoint, litre-level)
    precise_entity = next(
        e for e in entries if e.unique_id == f"{MOCK_CONTRACT_ID}_index_precise_m3"
    )
    state = hass.states.get(precise_entity.entity_id)
    assert state is not None
    assert float(state.state) == 193.842

    # Find the total_readings entity
    readings_entity = next(
        e for e in entries if e.unique_id == f"{MOCK_CONTRACT_ID}_total_readings"
    )
    state = hass.states.get(readings_entity.entity_id)
    assert state is not None
    assert int(float(state.state)) == 10

    # Reading dates are DATE sensors: the state stays ``YYYY-MM-DD`` (#129).
    date_entity = next(e for e in entries if e.unique_id == f"{MOCK_CONTRACT_ID}_last_reading_date")
    state = hass.states.get(date_entity.entity_id)
    assert state is not None
    assert state.state == "2026-03-05"
    assert state.attributes["device_class"] == SensorDeviceClass.DATE

    # The reading period is a DURATION in days.
    days_entity = next(e for e in entries if e.unique_id == f"{MOCK_CONTRACT_ID}_last_reading_days")
    state = hass.states.get(days_entity.entity_id)
    assert state is not None
    assert int(float(state.state)) == 94
    assert state.attributes["device_class"] == SensorDeviceClass.DURATION
    assert state.attributes["unit_of_measurement"] == UnitOfTime.DAYS


def test_restarting_counters_are_total_increasing() -> None:
    """A counter that restarts from zero is TOTAL_INCREASING (#172).

    As a TOTAL without ``last_reset``, its restart would be recorded as a
    negative consumption in the long-term statistics.
    """
    increasing = {
        description.key
        for description in SENSOR_DESCRIPTIONS
        if description.state_class is SensorStateClass.TOTAL_INCREASING
    }
    assert increasing == {
        "current_month_m3",
        "current_month_litres",
        "current_year_m3",
        "index_m3",
        "index_precise_m3",
    }
