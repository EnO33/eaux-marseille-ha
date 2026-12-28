"""Helpers of the Home Assistant test package installed in this environment.

``pytest_homeassistant`` follows Home Assistant since 2026.11. The "minimum"
CI leg still runs its predecessor (see ``requirements_test_minimum.txt``).
"""

from __future__ import annotations

try:
    from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed
    from pytest_homeassistant.components.diagnostics import get_diagnostics_for_config_entry
except ModuleNotFoundError:
    from pytest_homeassistant_custom_component.common import (
        MockConfigEntry,
        async_fire_time_changed,
    )
    from pytest_homeassistant_custom_component.components.diagnostics import (
        get_diagnostics_for_config_entry,
    )

__all__ = ["MockConfigEntry", "async_fire_time_changed", "get_diagnostics_for_config_entry"]
