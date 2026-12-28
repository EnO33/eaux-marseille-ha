"""Historical statistics importer for Eaux de Marseille.

Backfills monthly water consumption into the Home Assistant recorder
using the external-statistics API — plus a daily series for contracts
whose meter exposes daily telemetry (JOURNEE granularity).

The full monthly series is re-imported on every run and the recorder
points are overwritten (``async_add_external_statistics`` upserts by
``(statistic_id, start)``). This is deliberate: the portal revises
recent months — the current month grows from a partial value to its
final total, and quarterly-read meters get their months reconciled
when a reading lands. An "import once, never touch again" approach
froze those months on stale partial values (#31). Re-deriving the
whole series from the live data each run keeps the Energy dashboard
correct and is self-healing for already-corrupted statistics. Only the
years before last are served from the client's memory (#98): the portal
no longer revises them. A year the portal does not serve keeps the points
already recorded (#170).
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

# `get_instance` is the documented public helper but isn't re-exported
# in __all__ on the recorder package, so mypy flags the import.
from homeassistant.components.recorder import get_instance  # type: ignore[attr-defined]
from homeassistant.components.recorder.models import (
    StatisticData,
    StatisticMeanType,
    StatisticMetaData,
)
from homeassistant.components.recorder.statistics import (
    async_add_external_statistics,
    statistics_during_period,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfVolume
from homeassistant.core import HomeAssistant
from homeassistant.helpers import issue_registry as ir

from ._series import Points, cumulate, points_from_entries
from .api import EauxDeMarseilleClient
from .const import CONF_CONTRACT_ID, DOMAIN, PORTAL_TZ, portal_now

_LOGGER = logging.getLogger(__name__)

_START_YEAR = 2024
_ISSUE_STATS_IMPORT_FAILED = "statistics_import_failed"


async def async_import_historical_statistics(
    hass: HomeAssistant,
    client: EauxDeMarseilleClient,
    entry: ConfigEntry,
) -> bool:
    """Re-import the full monthly statistics series into the HA recorder.

    Always re-derives every month from the live portal data and
    overwrites the recorder points, so revised/partial months are
    corrected rather than frozen (#31).

    Failures surface as a HA repair issue (Settings -> Repairs) so the
    user gets actionable feedback instead of a silent log line. A
    previously raised issue is cleared on the next successful run.

    Returns whether the import succeeded, for the callers that report it.
    """
    if "recorder" not in hass.config.components:
        _LOGGER.info("The recorder is not loaded: no statistics to import into")
        return False

    contract_id: str = entry.data[CONF_CONTRACT_ID]
    # Not the contract number: the diagnostics list the issue ids unredacted (#183).
    issue_id = f"{_ISSUE_STATS_IMPORT_FAILED}_{entry.entry_id}"
    try:
        # Recorder may not be ready yet at HACS startup time.
        instance = get_instance(hass)
        await instance.async_db_ready
        # Let queued writes land first, such as the clearing done by a
        # migration: the import may read the recorded points back.
        await instance.async_block_till_done()

        _LOGGER.debug("Starting statistics (re)import")
        imported = await _import_series(
            hass,
            client,
            f"{DOMAIN}:monthly_consumption_{contract_id}",
            f"Eaux de Marseille {contract_id} — Monthly consumption",
            client.fetch_monthly_range,
        )
        # Contracts whose meter exposes daily telemetry (JOURNEE granularity)
        # also get a daily statistic. ``fetch_daily_range`` returns no entries
        # for the others: best-effort, so its failures raise no issue.
        await _import_series(
            hass,
            client,
            daily_statistic_id(contract_id),
            f"Eaux de Marseille {contract_id} — Daily consumption",
            client.fetch_daily_range,
        )
    except Exception as err:
        # No traceback: the chained errors would print the contract number.
        _LOGGER.error(  # noqa: TRY400
            "Error during historical statistics import: %s", client.redact(repr(err))
        )
        imported = False

    if imported:
        # Clear any previously raised repair issue.
        ir.async_delete_issue(hass, DOMAIN, issue_id)
    else:
        ir.async_create_issue(
            hass,
            DOMAIN,
            issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key=_ISSUE_STATS_IMPORT_FAILED,
            translation_placeholders={"contract_id": contract_id},
            learn_more_url="https://github.com/EnO33/eaux-marseille-ha/issues",
        )
    return imported


def daily_statistic_id(contract_id: str) -> str:
    """The external statistic holding the contract's daily consumption."""
    return f"{DOMAIN}:daily_consumption_{contract_id}"


async def _import_series(
    hass: HomeAssistant,
    client: EauxDeMarseilleClient,
    statistic_id: str,
    name: str,
    fetch_range: Callable[[int], Awaitable[list[dict[str, Any]]]],
) -> bool:
    """Rebuild one statistic from ``_START_YEAR`` to now; ``False`` if every year failed.

    The cumulative ``sum`` is recomputed from zero every time, so overwriting
    the recorder points yields a consistent set whatever the portal revised.
    A year the portal does not serve (outage, rejection, history no longer
    kept) contributes the points already recorded: without them every later
    sum would drop by the volume of that year (#170).
    """
    points: Points = {}
    years = range(_START_YEAR, portal_now().year + 1)
    failures = 0

    for year in years:
        entries: list[dict[str, Any]] = []
        try:
            entries = await fetch_range(year)
        except Exception as err:
            _LOGGER.warning("Could not fetch history for %d: %s", year, client.redact(str(err)))
            failures += 1
        _LOGGER.debug("Year %d: fetched %d entries", year, len(entries))
        points |= points_from_entries(entries) or await _recorded_points(hass, statistic_id, year)

    if failures == len(years):
        return False
    if points:
        stats = [
            StatisticData(start=start, state=consumption, sum=total)
            for start, consumption, total in cumulate(points)
        ]
        async_add_external_statistics(hass, _build_metadata(statistic_id, name), stats)
        _LOGGER.info(
            "Imported %d points into a statistic (total sum: %s m³)", len(stats), stats[-1]["sum"]
        )
    return True


async def _recorded_points(hass: HomeAssistant, statistic_id: str, year: int) -> Points:
    """The points the recorder already holds for ``year``."""
    recorded = await get_instance(hass).async_add_executor_job(
        statistics_during_period,
        hass,
        datetime(year, 1, 1, tzinfo=PORTAL_TZ),
        datetime(year + 1, 1, 1, tzinfo=PORTAL_TZ),
        {statistic_id},
        "hour",
        {"volume": UnitOfVolume.CUBIC_METERS},
        {"state"},
    )
    return {
        datetime.fromtimestamp(row["start"], UTC): state
        for row in recorded.get(statistic_id, [])
        if (state := row.get("state")) is not None
    }


def _build_metadata(statistic_id: str, name: str) -> StatisticMetaData:
    """Build the recorder metadata for a consumption statistic.

    ``mean_type=StatisticMeanType.NONE`` is the canonical replacement for
    the legacy ``has_mean=False`` flag (which HA core deprecated and
    removed in 2026.4). Water consumption is a counter, so no mean is
    recorded.

    ``unit_class`` must be set explicitly to the volume class. The
    recorder does not derive it for external statistics, and the Energy
    dashboard's water source picker filters strictly on
    ``unit_class == "volume"`` (the statistics-graph card's picker does
    too) — leaving it ``None`` makes the statistic invisible in both, even
    though its unit is m³. Entity-backed water statistics get ``"volume"``
    automatically; we mirror that. The literal matches
    ``homeassistant.util.unit_conversion.VolumeConverter.UNIT_CLASS`` (not
    imported, to keep this module loadable under the lightweight test
    stubs).
    """
    metadata: StatisticMetaData = {
        "mean_type": StatisticMeanType.NONE,
        "has_sum": True,
        "name": name,
        "source": DOMAIN,
        "statistic_id": statistic_id,
        "unit_class": "volume",
        "unit_of_measurement": UnitOfVolume.CUBIC_METERS,
    }
    return metadata
