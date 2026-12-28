"""Config flow for Eaux de Marseille."""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.helpers.selector import (
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .api import (
    EauxDeMarseilleApiError,
    EauxDeMarseilleAuthError,
    EauxDeMarseilleClient,
    EauxDeMarseilleContractError,
)
from .const import CONF_CONTRACT_ID, CONF_PROVIDER, DEFAULT_PROVIDER, DOMAIN, Provider

_LOGGER = logging.getLogger(__name__)

# Provider dropdown; labels live under "selector.provider" in strings.json.
_PROVIDER_SELECTOR = SelectSelector(
    SelectSelectorConfig(
        options=[provider.value for provider in Provider],
        translation_key=CONF_PROVIDER,
        mode=SelectSelectorMode.DROPDOWN,
    )
)

# Entry titles are stored once and cannot be translated: keep them
# language-neutral ("SEM 1234567").
_TITLE_PREFIX = {
    Provider.SEM: "SEM",
    Provider.SEMM: "SEMM",
    Provider.VIVAIGO: "Vivaigo",
}

# The contract number goes into URL paths and the mobility request body:
# accept only characters that cannot change the path (no "/", "?", "..").
# Letters, "-" and "_" are allowed because the SEMM and Vivaigo formats
# are not verified on a real contract.
_CONTRACT_ID_RE = re.compile(r"[A-Za-z0-9_-]{1,32}")

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_PROVIDER, default=DEFAULT_PROVIDER.value): _PROVIDER_SELECTOR,
        vol.Required(CONF_USERNAME): str,
        vol.Required(CONF_PASSWORD): str,
        vol.Required(CONF_CONTRACT_ID): str,
    }
)

STEP_REAUTH_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_PASSWORD): str,
    }
)


def _reconfigure_schema(username: str) -> vol.Schema:
    """Return the reconfigure form, pre-filled with ``username`` (never the password)."""
    return vol.Schema(
        {
            vol.Required(CONF_USERNAME, default=username): str,
            vol.Required(CONF_PASSWORD): str,
        }
    )


def _entry_title(provider: Provider, contract_id: str) -> str:
    """Return the config entry title, e.g. ``"SEM 1234567"``."""
    return f"{_TITLE_PREFIX[provider]} {contract_id}"


def _with_clean_contract(user_input: dict[str, Any]) -> dict[str, Any] | None:
    """Return ``user_input`` with the contract number stripped, or ``None`` if malformed."""
    contract_id = user_input[CONF_CONTRACT_ID].strip()
    if not _CONTRACT_ID_RE.fullmatch(contract_id):
        return None
    return {**user_input, CONF_CONTRACT_ID: contract_id}


async def _validate_credentials(data: Mapping[str, Any]) -> str | None:
    """Authenticate against the portal and check the contract belongs to the account.

    ``data`` has the shape of the config entry data.

    Returns:
        ``None`` on success, or one of ``"invalid_auth"`` / ``"invalid_contract"``
        / ``"cannot_connect"`` as an error key compatible with HA's config-flow
        error reporting.
    """
    client = EauxDeMarseilleClient(
        login=data[CONF_USERNAME],
        password=data[CONF_PASSWORD],
        contract_id=data[CONF_CONTRACT_ID],
        provider=Provider(data.get(CONF_PROVIDER, DEFAULT_PROVIDER.value)),
    )
    try:
        await client.authenticate()
        await client.check_contract()
    except EauxDeMarseilleAuthError as err:
        _LOGGER.warning("Authentication failed: %s", client.redact(str(err)))
        return "invalid_auth"
    except EauxDeMarseilleContractError as err:
        _LOGGER.warning("Contract check failed: %s", client.redact(str(err)))
        return "invalid_contract"
    except EauxDeMarseilleApiError as err:
        # No traceback: the chained errors would print the contract number.
        _LOGGER.error("API error during setup: %s", client.redact(str(err)))  # noqa: TRY400
        return "cannot_connect"
    except Exception:
        _LOGGER.exception("Unexpected error during authentication")
        return "cannot_connect"
    finally:
        await client.close()
    return None


class EauxDeMarseilleConfigFlow(ConfigFlow, domain=DOMAIN):  # type: ignore[call-arg]
    """Handle the configuration flow for Eaux de Marseille."""

    VERSION = 1
    # 1.2: daily statistic cleared once to drop points dated in the host zone (#130).
    MINOR_VERSION = 2

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}

        if user_input is not None:
            user_input = _with_clean_contract(user_input)
            if user_input is None:
                errors[CONF_CONTRACT_ID] = "invalid_contract_format"
        if user_input is not None:
            provider = Provider(user_input[CONF_PROVIDER])
            # Make the unique_id provider-aware so users can configure the
            # same contract number on both portals (extremely unlikely but
            # cheap to support).
            await self.async_set_unique_id(f"{provider.value}_{user_input[CONF_CONTRACT_ID]}")
            self._abort_if_unique_id_configured()

            error = await _validate_credentials(user_input)
            if error is None:
                return self.async_create_entry(
                    title=_entry_title(provider, user_input[CONF_CONTRACT_ID]),
                    data=user_input,
                )
            errors["base"] = error

        return self.async_show_form(
            step_id="user",
            data_schema=STEP_USER_DATA_SCHEMA,
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """Start the reauth flow for an existing entry."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask the user to re-enter the portal password."""
        entry = self._get_reauth_entry()
        return await self._async_step_update_credentials(
            entry,
            user_input,
            step_id="reauth_confirm",
            data_schema=STEP_REAUTH_DATA_SCHEMA,
            description_placeholders={"username": entry.data[CONF_USERNAME]},
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Change the portal email address or password in place.

        The provider and the contract are not offered: they identify the
        entry, its device, its entities and its statistics. Another contract
        is another entry.
        """
        entry = self._get_reconfigure_entry()
        return await self._async_step_update_credentials(
            entry,
            user_input,
            step_id="reconfigure",
            data_schema=_reconfigure_schema(entry.data[CONF_USERNAME]),
            description_placeholders={"title": entry.title},
        )

    async def _async_step_update_credentials(
        self,
        entry: ConfigEntry,
        user_input: dict[str, Any] | None,
        *,
        step_id: str,
        data_schema: vol.Schema,
        description_placeholders: dict[str, str],
    ) -> ConfigFlowResult:
        """Show a credentials form; once the portal accepts them, update and reload ``entry``."""
        errors: dict[str, str] = {}

        if user_input is not None:
            error = await _validate_credentials({**entry.data, **user_input})
            if error is None:
                return self.async_update_reload_and_abort(entry, data_updates=user_input)
            errors["base"] = error

        return self.async_show_form(
            step_id=step_id,
            data_schema=data_schema,
            description_placeholders=description_placeholders,
            errors=errors,
        )
