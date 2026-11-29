"""Binary sensor: is any charger free."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorEntity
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
    """Create a binary sensor per station."""
    for subentry in entry.subentries.values():
        async_add_entities(
            [AnyFreeSensor(entry.runtime_data, subentry)],
            config_subentry_id=subentry.subentry_id,
        )


class AnyFreeSensor(StationEntity, BinarySensorEntity):
    """On when at least one charging point is free."""

    _attr_translation_key = "any_free"
    _attr_icon = "mdi:ev-station"

    def __init__(self, coordinator: ChargerCoordinator, subentry: ConfigSubentry) -> None:
        super().__init__(coordinator, subentry, "any_free")

    @property
    def is_on(self) -> bool | None:
        available = self.status.available if self.status else None
        return None if available is None else available > 0
