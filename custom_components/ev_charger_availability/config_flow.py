"""Config flow for EV Charger Availability."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    ConfigSubentryFlow,
    OptionsFlow,
    SubentryFlowResult,
)
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    LocationSelector,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import (
    CONF_API_KEY,
    CONF_FAST_INTERVAL,
    CONF_PROVIDER,
    CONF_SCAN_INTERVAL,
    CONF_STATION_ID,
    CONF_STATION_NAME,
    CONF_WATCH_TIMEOUT,
    DEFAULT_FAST_INTERVAL,
    DEFAULT_RADIUS,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_WATCH_TIMEOUT,
    DOMAIN,
    MIN_SCAN_INTERVAL,
    SUBENTRY_STATION,
)
from .providers import KEYED_PROVIDERS, PROVIDERS, create_provider
from .providers.base import ProviderAuthError, ProviderConnectionError

CONF_QUERY = "query"
CONF_RADIUS = "radius"
CONF_LOCATION = "location"
CONF_LIVE_ONLY = "live_only"
CONF_STATION = "station"


class EVChargerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a provider."""

    VERSION = 1

    def __init__(self) -> None:
        self._provider: str | None = None

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return EVChargerOptionsFlow()

    @classmethod
    @callback
    def async_get_supported_subentry_types(
        cls, config_entry: ConfigEntry
    ) -> dict[str, type[ConfigSubentryFlow]]:
        return {SUBENTRY_STATION: StationSubentryFlow}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            self._provider = user_input[CONF_PROVIDER]
            await self.async_set_unique_id(self._provider)
            self._abort_if_unique_id_configured()
            if self._provider in KEYED_PROVIDERS:
                return await self.async_step_api_key()
            return await self._validate_and_create(None)
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_PROVIDER): SelectSelector(
                        SelectSelectorConfig(
                            options=PROVIDERS,
                            translation_key=CONF_PROVIDER,
                            mode=SelectSelectorMode.LIST,
                        )
                    )
                }
            ),
        )

    async def async_step_api_key(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            result = await self._validate_and_create(user_input[CONF_API_KEY], errors)
            if result:
                return result
        return self.async_show_form(
            step_id="api_key",
            data_schema=_api_key_schema(),
            errors=errors,
            description_placeholders={"provider": self._provider or ""},
        )

    async def _validate_and_create(
        self, api_key: str | None, errors: dict[str, str] | None = None
    ) -> ConfigFlowResult | None:
        assert self._provider
        errors = errors if errors is not None else {}
        error = await _validate(self.hass, self._provider, api_key)
        if error:
            if self._provider in KEYED_PROVIDERS:
                errors["base"] = error
                return None
            return self.async_abort(reason=error)
        data: dict[str, Any] = {CONF_PROVIDER: self._provider}
        if api_key:
            data[CONF_API_KEY] = api_key
        return self.async_create_entry(
            title=PROVIDER_TITLES[self._provider], data=data
        )

    async def async_step_reauth(
        self, entry_data: dict[str, Any]
    ) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            error = await _validate(
                self.hass, entry.data[CONF_PROVIDER], user_input[CONF_API_KEY]
            )
            if not error:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_API_KEY: user_input[CONF_API_KEY]}
                )
            errors["base"] = error
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=_api_key_schema(),
            errors=errors,
            description_placeholders={"provider": entry.title},
        )


PROVIDER_TITLES = {
    "mobidata_bw": "MobiData BW (Mobilithek)",
    "tomtom": "TomTom",
    "nobil": "NOBIL",
    "google_places": "Google Places",
}


def _api_key_schema() -> vol.Schema:
    return vol.Schema(
        {
            vol.Required(CONF_API_KEY): TextSelector(
                TextSelectorConfig(type=TextSelectorType.PASSWORD)
            )
        }
    )


async def _validate(hass, provider: str, api_key: str | None) -> str | None:
    """Return an error key or ``None`` if the provider works."""
    try:
        await create_provider(
            provider, async_get_clientsession(hass), api_key
        ).validate()
    except ProviderAuthError:
        return "invalid_auth"
    except ProviderConnectionError:
        return "cannot_connect"
    return None


class EVChargerOptionsFlow(OptionsFlow):
    """Polling intervals and alarm time limit."""

    def _number(self, key: str, default: int, minimum: int, maximum: int):
        return vol.Required(
            key, default=self.config_entry.options.get(key, default)
        ), NumberSelector(
            NumberSelectorConfig(
                min=minimum,
                max=maximum,
                unit_of_measurement="min",
                mode=NumberSelectorMode.BOX,
            )
        )

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                data={key: int(value) for key, value in user_input.items()}
            )
        fields = dict(
            [
                self._number(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL, MIN_SCAN_INTERVAL, 60),
                self._number(CONF_FAST_INTERVAL, DEFAULT_FAST_INTERVAL, 1, 30),
                self._number(CONF_WATCH_TIMEOUT, DEFAULT_WATCH_TIMEOUT, 5, 1440),
            ]
        )
        return self.async_show_form(step_id="init", data_schema=vol.Schema(fields))


class StationSubentryFlow(ConfigSubentryFlow):
    """Search for and add a charging station."""

    def __init__(self) -> None:
        self._stations: dict[str, Any] = {}

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        entry = self._get_entry()
        provider = create_provider(
            entry.data[CONF_PROVIDER],
            async_get_clientsession(self.hass),
            entry.data.get(CONF_API_KEY),
        )
        errors: dict[str, str] = {}
        if user_input is not None:
            location = user_input[CONF_LOCATION]
            try:
                stations = await provider.search_stations(
                    location["latitude"],
                    location["longitude"],
                    int(user_input[CONF_RADIUS]),
                    user_input.get(CONF_QUERY) or None,
                )
            except ProviderAuthError:
                errors["base"] = "invalid_auth"
            except ProviderConnectionError:
                errors["base"] = "cannot_connect"
            else:
                if user_input[CONF_LIVE_ONLY]:
                    stations = [s for s in stations if s.live]
                existing = {
                    sub.data[CONF_STATION_ID] for sub in entry.subentries.values()
                }
                self._stations = {
                    s.station_id: s for s in stations if s.station_id not in existing
                }
                if self._stations:
                    return await self.async_step_select()
                errors["base"] = "no_stations"

        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_LOCATION,
                        default={
                            "latitude": self.hass.config.latitude,
                            "longitude": self.hass.config.longitude,
                        },
                    ): LocationSelector(),
                    vol.Required(CONF_RADIUS, default=DEFAULT_RADIUS): NumberSelector(
                        NumberSelectorConfig(
                            min=100,
                            max=20000,
                            step=100,
                            unit_of_measurement="m",
                            mode=NumberSelectorMode.BOX,
                        )
                    ),
                    vol.Optional(CONF_QUERY): TextSelector(),
                    vol.Required(CONF_LIVE_ONLY, default=True): bool,
                }
            ),
            errors=errors,
        )

    async def async_step_select(
        self, user_input: dict[str, Any] | None = None
    ) -> SubentryFlowResult:
        if user_input is not None:
            station = self._stations[user_input[CONF_STATION]]
            return self.async_create_entry(
                title=station.name,
                data={
                    CONF_STATION_ID: station.station_id,
                    CONF_STATION_NAME: station.name,
                },
                unique_id=station.station_id,
            )
        return self.async_show_form(
            step_id="select",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_STATION): SelectSelector(
                        SelectSelectorConfig(
                            options=[
                                SelectOptionDict(value=sid, label=s.label)
                                for sid, s in self._stations.items()
                            ],
                            mode=SelectSelectorMode.LIST,
                        )
                    )
                }
            ),
        )
