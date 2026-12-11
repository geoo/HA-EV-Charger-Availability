"""EV Charger Availability integration."""

from __future__ import annotations

from pathlib import Path

from homeassistant.components.frontend import add_extra_js_url
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.typing import ConfigType

from .const import CARD_URL, CONF_API_KEY, CONF_PROVIDER
from .coordinator import ChargerCoordinator
from .providers import create_provider

PLATFORMS = [
    Platform.BUTTON,
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.SELECT,
    Platform.EVENT,
]

type ChargerConfigEntry = ConfigEntry[ChargerCoordinator]


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Serve and register the Lovelace card."""
    path = Path(__file__).parent / "www" / "ev-charger-card.js"
    await hass.http.async_register_static_paths(
        [StaticPathConfig(CARD_URL, str(path), False)]
    )
    add_extra_js_url(hass, CARD_URL)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ChargerConfigEntry) -> bool:
    """Set up a provider."""
    provider = create_provider(
        entry.data[CONF_PROVIDER],
        async_get_clientsession(hass),
        entry.data.get(CONF_API_KEY),
    )
    coordinator = ChargerCoordinator(hass, entry, provider)
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    entry.async_on_unload(entry.add_update_listener(_async_reload))
    return True


async def _async_reload(hass: HomeAssistant, entry: ChargerConfigEntry) -> None:
    """Reload on options or station changes."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: ChargerConfigEntry) -> bool:
    """Unload a provider."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
