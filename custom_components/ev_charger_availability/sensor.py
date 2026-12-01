"""Sensors for free charging points."""

from __future__ import annotations

from typing import Any

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.config_entries import ConfigSubentry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import ChargerConfigEntry
from .const import CONF_STATION_ID, CONNECTOR_LABELS
from .coordinator import ChargerCoordinator
from .entity import StationEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ChargerConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Create station and per-connector-type sensors, adding new types dynamically."""
    coordinator = entry.runtime_data
    for subentry in entry.subentries.values():
        async_add_entities(
            [FreeChargersSensor(coordinator, subentry)],
            config_subentry_id=subentry.subentry_id,
        )
        _track_connector_sensors(coordinator, subentry, async_add_entities)


def _track_connector_sensors(
    coordinator: ChargerCoordinator,
    subentry: ConfigSubentry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    known: set[str] = set()

    def _add_new() -> None:
        status = coordinator.data.get(subentry.data[CONF_STATION_ID])
        if status is None:
            return
        new = [g for g in status.groups if g.connector_type not in known]
        known.update(g.connector_type for g in new)
        if new:
            async_add_entities(
                [ConnectorFreeSensor(coordinator, subentry, g.connector_type) for g in new],
                config_subentry_id=subentry.subentry_id,
            )

    _add_new()
    coordinator.config_entry.async_on_unload(coordinator.async_add_listener(_add_new))


class FreeChargersSensor(StationEntity, SensorEntity):
    """Number of free charging points at a station."""

    _attr_translation_key = "free_chargers"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:ev-station"
    # Changes on every poll; keep it out of the recorder database.
    _unrecorded_attributes = frozenset({"last_fetched"})

    def __init__(self, coordinator: ChargerCoordinator, subentry: ConfigSubentry) -> None:
        super().__init__(coordinator, subentry, "free")

    @property
    def native_value(self) -> int | None:
        return self.status.available if self.status else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if not (status := self.status):
            return None
        return {
            "total": status.total,
            "occupied": status.occupied,
            "reserved": status.reserved,
            "out_of_order": status.out_of_order,
            "last_updated": status.last_updated.isoformat() if status.last_updated else None,
            "last_fetched": (
                self.coordinator.last_fetched.isoformat()
                if self.coordinator.last_fetched
                else None
            ),
            "connectors": [
                {
                    "type": g.connector_type,
                    "label": CONNECTOR_LABELS.get(g.connector_type, g.connector_type),
                    "total": g.total,
                    "available": g.available,
                    "max_power_kw": g.max_power_kw,
                }
                for g in status.groups
            ],
        }


class ConnectorFreeSensor(StationEntity, SensorEntity):
    """Number of free charging points of one connector type."""

    _attr_translation_key = "free_connector"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_icon = "mdi:ev-plug-type2"

    def __init__(
        self,
        coordinator: ChargerCoordinator,
        subentry: ConfigSubentry,
        connector_type: str,
    ) -> None:
        super().__init__(coordinator, subentry, f"free_{connector_type}")
        self._connector_type = connector_type
        self._attr_translation_placeholders = {
            "connector": CONNECTOR_LABELS.get(connector_type, connector_type)
        }

    @property
    def _group(self):
        if not (status := self.status):
            return None
        return next(
            (g for g in status.groups if g.connector_type == self._connector_type), None
        )

    @property
    def available(self) -> bool:
        return super().available and self._group is not None

    @property
    def native_value(self) -> int | None:
        return self._group.available if self._group else None

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        if not (group := self._group):
            return None
        return {
            "total": group.total,
            "occupied": group.occupied,
            "reserved": group.reserved,
            "out_of_order": group.out_of_order,
            "max_power_kw": group.max_power_kw,
        }
