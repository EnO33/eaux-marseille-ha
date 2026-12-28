"""Keep ``icons.json`` in line with the sensors and the actions.

These tests require a full Home Assistant environment and only run in CI.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from custom_components.eaux_marseille import services
from custom_components.eaux_marseille._sensor_descriptions import SENSOR_DESCRIPTIONS

pytestmark = pytest.mark.ha_required

_ICONS = Path(services.__file__ or "").with_name("icons.json")


def test_every_sensor_has_exactly_one_icon_source() -> None:
    """The device class provides the icon; ``icons.json`` covers the sensors without one."""
    without_device_class = {d.translation_key for d in SENSOR_DESCRIPTIONS if not d.device_class}
    icons = json.loads(_ICONS.read_text(encoding="utf-8"))
    assert set(icons["entity"]["sensor"]) == without_device_class


def test_every_action_has_an_icon() -> None:
    icons = json.loads(_ICONS.read_text(encoding="utf-8"))
    assert set(icons["services"]) == {
        services.SERVICE_REFRESH,
        services.SERVICE_REIMPORT_STATISTICS,
    }
