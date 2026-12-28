"""Tests for the Eaux de Marseille config flow.

These tests require a full Home Assistant environment and only run in CI.
"""

from __future__ import annotations

from contextlib import ExitStack
from unittest.mock import MagicMock, patch

import pytest
from homeassistant import config_entries
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType, InvalidData

from custom_components.eaux_marseille.api import (
    EauxDeMarseilleApiError,
    EauxDeMarseilleAuthError,
    EauxDeMarseilleContractError,
)
from custom_components.eaux_marseille.const import CONF_CONTRACT_ID, CONF_PROVIDER, DOMAIN

from .conftest import MOCK_CONFIG_ENTRY_DATA, MOCK_CONSUMPTION, MOCK_CONTRACT_ID

pytestmark = [pytest.mark.ha_required, pytest.mark.usefixtures("enable_custom_integrations")]


def _full_client_mock(mock_client: MagicMock):
    """Patch every import path that constructs an EauxDeMarseilleClient.

    The config flow validates credentials with one client, but on
    ``CREATE_ENTRY`` / reauth-reload Home Assistant immediately calls
    ``async_setup_entry`` which builds the client via
    ``_client_factory.build_client``. Without patching that second path
    the real client runs and opens a real socket —
    Home Assistant's test package fails the test on socket access.

    The coordinator's update method and the statistics importer are
    patched alongside so the post-create setup is fully offline.
    """
    return [
        patch(
            "custom_components.eaux_marseille.config_flow.EauxDeMarseilleClient",
            return_value=mock_client,
        ),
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
    ]


async def test_user_flow_success(hass: HomeAssistant, mock_client: MagicMock) -> None:
    """Test a successful config flow from the user step."""
    with ExitStack() as stack:
        for cm in _full_client_mock(mock_client):
            stack.enter_context(cm)
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "user"

        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input=MOCK_CONFIG_ENTRY_DATA
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == f"SEM {MOCK_CONTRACT_ID}"
    assert result["data"] == MOCK_CONFIG_ENTRY_DATA


async def test_user_flow_invalid_auth(hass: HomeAssistant, mock_client: MagicMock) -> None:
    """Test config flow handles invalid credentials."""
    mock_client.authenticate.side_effect = EauxDeMarseilleAuthError("Bad creds")

    with patch(
        "custom_components.eaux_marseille.config_flow.EauxDeMarseilleClient",
        return_value=mock_client,
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input=MOCK_CONFIG_ENTRY_DATA
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_user_flow_cannot_connect(hass: HomeAssistant, mock_client: MagicMock) -> None:
    """Test config flow handles connection errors."""
    mock_client.authenticate.side_effect = Exception("Network error")

    with patch(
        "custom_components.eaux_marseille.config_flow.EauxDeMarseilleClient",
        return_value=mock_client,
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input=MOCK_CONFIG_ENTRY_DATA
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_user_flow_invalid_contract(hass: HomeAssistant, mock_client: MagicMock) -> None:
    """A contract number outside the account is rejected before the entry exists."""
    mock_client.check_contract.side_effect = EauxDeMarseilleContractError("HTTP 404")

    with patch(
        "custom_components.eaux_marseille.config_flow.EauxDeMarseilleClient",
        return_value=mock_client,
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input=MOCK_CONFIG_ENTRY_DATA
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_contract"}


async def test_user_flow_duplicate(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry
) -> None:
    """Test config flow aborts on duplicate contract."""
    with patch(
        "custom_components.eaux_marseille.config_flow.EauxDeMarseilleClient",
        return_value=mock_client,
    ):
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input=MOCK_CONFIG_ENTRY_DATA
        )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


# ----------------------------------------------------------------------
# Reauthentication flow
# ----------------------------------------------------------------------


async def test_reauth_flow_success(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry
) -> None:
    """Reauth with valid credentials updates the entry password and reloads."""
    with ExitStack() as stack:
        for cm in _full_client_mock(mock_client):
            stack.enter_context(cm)
        result = await mock_config_entry.start_reauth_flow(hass)
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "reauth_confirm"

        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input={CONF_PASSWORD: "new-password"}
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert mock_config_entry.data[CONF_PASSWORD] == "new-password"


async def test_reauth_flow_invalid_auth(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry
) -> None:
    """Reauth with bad credentials shows the form again with an error."""
    mock_client.authenticate.side_effect = EauxDeMarseilleAuthError("still bad")

    with patch(
        "custom_components.eaux_marseille.config_flow.EauxDeMarseilleClient",
        return_value=mock_client,
    ):
        result = await mock_config_entry.start_reauth_flow(hass)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input={CONF_PASSWORD: "wrong-password"}
        )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reauth_confirm"
    assert result["errors"] == {"base": "invalid_auth"}


async def test_reauth_flow_cannot_connect(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry
) -> None:
    """Reauth handles connection errors during validation."""
    mock_client.authenticate.side_effect = EauxDeMarseilleApiError("portal down")

    with patch(
        "custom_components.eaux_marseille.config_flow.EauxDeMarseilleClient",
        return_value=mock_client,
    ):
        result = await mock_config_entry.start_reauth_flow(hass)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input={CONF_PASSWORD: "any"}
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}


async def test_reauth_flow_invalid_contract(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry
) -> None:
    """Reauth reports a contract the account no longer holds."""
    mock_client.check_contract.side_effect = EauxDeMarseilleContractError("HTTP 404")

    with patch(
        "custom_components.eaux_marseille.config_flow.EauxDeMarseilleClient",
        return_value=mock_client,
    ):
        result = await mock_config_entry.start_reauth_flow(hass)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input={CONF_PASSWORD: "any"}
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_contract"}


_NEW_CREDENTIALS = {CONF_USERNAME: "new@example.com", CONF_PASSWORD: "new-password"}


async def test_reconfigure_flow_updates_the_credentials(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry
) -> None:
    """Reconfigure changes the credentials and keeps the contract, the utility and the title."""
    data, title = dict(mock_config_entry.data), mock_config_entry.title
    with ExitStack() as stack:
        for cm in _full_client_mock(mock_client):
            stack.enter_context(cm)
        result = await mock_config_entry.start_reconfigure_flow(hass)
        assert result["type"] is FlowResultType.FORM
        assert result["step_id"] == "reconfigure"
        # The contract and the utility identify the entry: not offered (#174).
        assert {str(key) for key in result["data_schema"].schema} == set(_NEW_CREDENTIALS)

        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input=_NEW_CREDENTIALS
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert mock_config_entry.data == {**data, **_NEW_CREDENTIALS}
    assert mock_config_entry.title == title


async def test_reconfigure_flow_invalid_contract(
    hass: HomeAssistant, mock_client: MagicMock, mock_config_entry
) -> None:
    """Reconfigure keeps the form open when the new account does not hold the contract."""
    mock_client.check_contract.side_effect = EauxDeMarseilleContractError("HTTP 404")

    with patch(
        "custom_components.eaux_marseille.config_flow.EauxDeMarseilleClient",
        return_value=mock_client,
    ):
        result = await mock_config_entry.start_reconfigure_flow(hass)
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input=_NEW_CREDENTIALS
        )

    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"
    assert result["errors"] == {"base": "invalid_contract"}


async def test_user_flow_rejects_unknown_provider(hass: HomeAssistant) -> None:
    """Out-of-range input is rejected by Home Assistant's own schema validation.

    Our schemas must be built with the library HA validates with (probatio
    since HA 2026.9, aliased as ``voluptuous``). If they were not, HA would
    not recognise the validation error and the flow would raise a foreign
    exception instead of ``InvalidData``.
    """
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    with pytest.raises(InvalidData):
        await hass.config_entries.flow.async_configure(
            result["flow_id"], {**MOCK_CONFIG_ENTRY_DATA, CONF_PROVIDER: "unknown"}
        )


_MALFORMED_CONTRACT_IDS = ["", "   ", "123/456", "../1234567", "1234567?x=1", "12 34", "1234%2F5"]


@pytest.mark.parametrize("contract_id", _MALFORMED_CONTRACT_IDS)
async def test_user_flow_rejects_malformed_contract(
    hass: HomeAssistant, mock_client: MagicMock, contract_id: str
) -> None:
    """A contract number that could change the request path never reaches the portal."""
    with patch(
        "custom_components.eaux_marseille.config_flow.EauxDeMarseilleClient",
        return_value=mock_client,
    ) as client_cls:
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input={**MOCK_CONFIG_ENTRY_DATA, CONF_CONTRACT_ID: contract_id}
        )

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_CONTRACT_ID: "invalid_contract_format"}
    client_cls.assert_not_called()


async def test_user_flow_strips_contract_whitespace(
    hass: HomeAssistant, mock_client: MagicMock
) -> None:
    """Spaces pasted around the contract number are dropped before it is stored."""
    with ExitStack() as stack:
        for cm in _full_client_mock(mock_client):
            stack.enter_context(cm)
        result = await hass.config_entries.flow.async_init(
            DOMAIN, context={"source": config_entries.SOURCE_USER}
        )
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            user_input={**MOCK_CONFIG_ENTRY_DATA, CONF_CONTRACT_ID: f"  {MOCK_CONTRACT_ID} "},
        )
        await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == MOCK_CONFIG_ENTRY_DATA
    assert result["result"].unique_id.endswith(f"_{MOCK_CONTRACT_ID}")
