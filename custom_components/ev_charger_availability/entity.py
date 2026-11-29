"""Shared entity base."""

from __future__ import annotations

from homeassistant.config_entries import ConfigSubentry
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_PROVIDER, CONF_STATION_ID, CONF_STATION_NAME, DOMAIN
from .coordinator import ChargerCoordinator
from .models import StationStatus


class StationEntity(CoordinatorEntity[ChargerCoordinator]):
    """Entity belonging to a station device."""

    _attr_has_entity_name = True

    def __init__(
        self, coordinator: ChargerCoordinator, subentry: ConfigSubentry, key: str
    ) -> None:
        super().__init__(coordinator)
        self._station_id: str = subentry.data[CONF_STATION_ID]
        provider = coordinator.config_entry.data[CONF_PROVIDER]
        self._attr_unique_id = f"{provider}_{self._station_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, f"{provider}_{self._station_id}")},
            name=subentry.data.get(CONF_STATION_NAME, subentry.title),
            manufacturer=coordinator.config_entry.title,
            model="Charging station",
        )

    @property
    def status(self) -> StationStatus | None:
        """Latest status or ``None`` if the provider returned nothing."""
        return self.coordinator.data.get(self._station_id)

    @property
    def available(self) -> bool:
        return super().available and self.status is not None
