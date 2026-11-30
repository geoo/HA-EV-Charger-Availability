"""Event entities: alarm result and free-count changes."""

from __future__ import annotations

from typing import Any

from homeassistant.components.event import EventEntity
from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ChargerConfigEntry
from .coordinator import EVENT_CHANGED, EVENT_EXPIRED, EVENT_FREE, ChargerCoordinator
from .entity import StationEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ChargerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Create the event entities per station."""
    for subentry in entry.subentries.values():
        async_add_entities(
            [
                WatchEvent(entry.runtime_data, subentry),
                ChangeEvent(entry.runtime_data, subentry),
            ],
            config_subentry_id=subentry.subentry_id,
        )


class StationEvent(StationEntity, EventEntity):
    """Forwards coordinator events of its own types for one station."""

    def __init__(
        self,
        coordinator: ChargerCoordinator,
        subentry: ConfigSubentry,
        key: str,
        event_types: list[str],
    ) -> None:
        super().__init__(coordinator, subentry, key)
        self._attr_event_types = event_types

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self.async_on_remove(self.coordinator.async_add_watch_listener(self._on_event))

    @callback
    def _on_event(self, station_id: str, event_type: str, data: dict[str, Any]) -> None:
        if station_id == self._station_id and event_type in self.event_types:
            self._trigger_event(event_type, data)
            self.async_write_ha_state()


class WatchEvent(StationEvent):
    """``free`` when the watched connector type has a free charging point."""

    _attr_translation_key = "watch_event"
    _attr_icon = "mdi:bell-ring"

    def __init__(self, coordinator: ChargerCoordinator, subentry: ConfigSubentry) -> None:
        super().__init__(coordinator, subentry, "watch_event", [EVENT_FREE, EVENT_EXPIRED])


class ChangeEvent(StationEvent):
    """``changed`` whenever the number of free charging points changes."""

    _attr_translation_key = "change_event"
    _attr_icon = "mdi:ev-station"

    def __init__(self, coordinator: ChargerCoordinator, subentry: ConfigSubentry) -> None:
        super().__init__(coordinator, subentry, "change_event", [EVENT_CHANGED])
