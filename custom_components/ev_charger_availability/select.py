"""Select entity to arm a free-charger alarm."""

from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ChargerConfigEntry
from .const import WATCH_ANY, WATCH_OFF
from .coordinator import ChargerCoordinator
from .entity import StationEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ChargerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Create a watch select per station."""
    for subentry in entry.subentries.values():
        async_add_entities(
            [WatchSelect(entry.runtime_data, subentry)],
            config_subentry_id=subentry.subentry_id,
        )


class WatchSelect(StationEntity, SelectEntity):
    """Choose what to wait for; fires the station's event entity once."""

    _attr_translation_key = "watch"
    _attr_icon = "mdi:bell-ring-outline"

    def __init__(self, coordinator: ChargerCoordinator, subentry: ConfigSubentry) -> None:
        super().__init__(coordinator, subentry, "watch")

    @property
    def _watch(self):
        return self.coordinator.watches.get(self._station_id)

    @property
    def options(self) -> list[str]:
        types = [g.connector_type for g in self.status.groups] if self.status else []
        if (watch := self._watch) and watch.target not in (WATCH_ANY, *types):
            types.append(watch.target)
        return [WATCH_OFF, WATCH_ANY, *types]

    @property
    def current_option(self) -> str:
        return watch.target if (watch := self._watch) else WATCH_OFF

    async def async_select_option(self, option: str) -> None:
        await self.coordinator.async_set_watch(
            self._station_id, None if option == WATCH_OFF else option
        )
