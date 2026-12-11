"""Buttons for charging stations."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ChargerConfigEntry
from .coordinator import ChargerCoordinator
from .entity import StationEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ChargerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Create a refresh button for each station."""
    coordinator = entry.runtime_data
    for subentry in entry.subentries.values():
        async_add_entities(
            [RefreshStationButton(coordinator, subentry)],
            config_subentry_id=subentry.subentry_id,
        )


class RefreshStationButton(StationEntity, ButtonEntity):
    """Request an immediate refresh for the provider's stations."""

    _attr_translation_key = "refresh"
    _attr_icon = "mdi:refresh"

    def __init__(
        self, coordinator: ChargerCoordinator, subentry: ConfigSubentry
    ) -> None:
        super().__init__(coordinator, subentry, "refresh")

    async def async_press(self) -> None:
        """Refresh all stations handled by this provider."""
        await self.coordinator.async_refresh()
