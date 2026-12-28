"""Null and mistyped nested fields never raise outside the exception hierarchy (#173)."""

from __future__ import annotations

from typing import Any

import pytest
from aioresponses import aioresponses

from custom_components.eaux_marseille._payload import number
from custom_components.eaux_marseille.api import ConsumptionData, EauxDeMarseilleClient
from custom_components.eaux_marseille.const import MOBILE_ENDPOINTS, Provider, portal_now

from .api.portal import (
    CONTRACT_ID,
    DAILY_RE,
    HISTORY_URL,
    LAST_BILLED_URL,
    LOGIN,
    MONTHLY_RE,
    register_auth_flow,
    register_granularities,
)

_MOBILE = MOBILE_ENDPOINTS[Provider.SEM].base_url
_UNUSABLE_LISTS = [None, "none", 3, {}, [None, "x", 1]]
_DATE = "2026-06-14T00:00:00+02:00"


@pytest.mark.parametrize("unusable", _UNUSABLE_LISTS)
def test_unusable_lists_read_as_no_data(unusable: Any) -> None:
    data = ConsumptionData.from_api_responses(
        {}, {"consommations": unusable}, {"resultats": unusable, "nbTotalResultats": None}
    )
    assert data == ConsumptionData.from_api_responses({}, {}, {})


def test_unusable_values_are_unknown_and_spare_the_others() -> None:
    data = ConsumptionData.from_api_responses(
        {"moyenne": "n/a", "valeurIndex": {}, "volumeConsoEnM3": 18.0},
        {"consommations": [{"volumeConsoEnM3": "?"}, {"volumeConsoEnM3": 2.5}]},
        {},
        daily_entries=[
            {"dateReleve": None, "valeurIndex": 1},
            {"dateReleve": _DATE, "valeurIndex": 213105},
        ],
    )
    assert data.daily_average_m3 is None
    assert data.index_m3 is None
    assert data.last_reading_m3 == 18.0
    assert data.current_year_m3 == 2.5
    assert data.index_precise_m3 == 213.105


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (3, 3),
        (3.5, 3.5),
        ("12", 12.0),
        (True, None),
        ("nan", None),
        ("inf", None),
        (None, None),
        ([], None),
    ],
)
def test_number(value: Any, expected: float | None) -> None:
    assert number(value) == expected


@pytest.mark.parametrize(
    "result",
    [
        None,
        [],
        {"SyntheseConso": None},
        *({"SyntheseConso": {"Releves": v}} for v in _UNUSABLE_LISTS),
    ],
)
async def test_poll_survives_null_charts_and_mobility_readings(result: Any) -> None:
    """The mobility fallback is best-effort whatever shape it answers with."""
    client = EauxDeMarseilleClient(login=LOGIN, password="password", contract_id=CONTRACT_ID)
    try:
        with aioresponses() as m:
            register_auth_flow(m)
            register_granularities(m)
            m.get(LAST_BILLED_URL, payload={"valeurIndex": 212})
            m.get(HISTORY_URL, payload={"resultats": None})
            m.get(MONTHLY_RE, payload={"consommations": None})
            m.get(DAILY_RE, payload={"consommations": None})
            m.post(f"{_MOBILE}/connect", payload={"Code": 100, "Token": "tok"})
            m.get(
                f"{_MOBILE}/getSyntheseConsoUnite/{CONTRACT_ID}",
                payload={"Code": 100, "Result": result},
            )
            data = await client.fetch()
    finally:
        await client.close()

    assert data.index_precise_m3 == 212
    assert data.current_year_m3 is None


async def test_daily_range_skips_null_mobility_months() -> None:
    client = EauxDeMarseilleClient(login=LOGIN, password="password", contract_id=CONTRACT_ID)
    try:
        with aioresponses() as m:
            register_auth_flow(m)
            register_granularities(m)
            m.get(DAILY_RE, payload={"consommations": None})
            m.post(f"{_MOBILE}/connect", payload={"Code": 100, "Token": "tok"})
            m.post(
                f"{_MOBILE}/getListeReleves/",
                payload={"Code": 100, "Result": {"Releves": [None, {"DateReleve": None}]}},
                repeat=True,
            )
            assert await client.fetch_daily_range(portal_now().year) == []
    finally:
        await client.close()
