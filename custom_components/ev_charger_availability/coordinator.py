"""Data update coordinator."""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    CONF_FAST_INTERVAL,
    CONF_SCAN_INTERVAL,
    CONF_STATION_ID,
    CONF_WATCH_TIMEOUT,
    DEFAULT_FAST_INTERVAL,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_WATCH_TIMEOUT,
    DOMAIN,
    WATCH_ANY,
)
from .models import StationStatus
from .providers.base import Provider, ProviderAuthError, ProviderConnectionError

_LOGGER = logging.getLogger(__name__)

EVENT_FREE = "free"
EVENT_EXPIRED = "expired"
EVENT_CHANGED = "changed"

WatchListener = Callable[[str, str, dict[str, Any]], None]


@dataclass(slots=True)
class Watch:
    """An armed alarm for a station."""

    target: str  # WATCH_ANY or a connector type
    expires_at: datetime


class ChargerCoordinator(DataUpdateCoordinator[dict[str, StationStatus]]):
    """Fetch the status of all stations of one provider in a single refresh."""

    config_entry: ConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: ConfigEntry, provider: Provider
    ) -> None:
        self._normal = timedelta(
            minutes=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL)
        )
        self._fast = timedelta(
            minutes=entry.options.get(CONF_FAST_INTERVAL, DEFAULT_FAST_INTERVAL)
        )
        self._watch_timeout = timedelta(
            minutes=entry.options.get(CONF_WATCH_TIMEOUT, DEFAULT_WATCH_TIMEOUT)
        )
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {entry.title}",
            update_interval=self._normal,
        )
        self.provider = provider
        self.watches: dict[str, Watch] = {}
        self._last_available: dict[str, int | None] = {}
        self.last_fetched: datetime | None = None
        self._watch_listeners: list[WatchListener] = []

    @property
    def station_ids(self) -> list[str]:
        """Station ids configured as subentries."""
        return [sub.data[CONF_STATION_ID] for sub in self.config_entry.subentries.values()]

    @callback
    def async_add_watch_listener(self, listener: WatchListener) -> Callable[[], None]:
        """Be notified when a watch fires or expires."""
        self._watch_listeners.append(listener)
        return lambda: self._watch_listeners.remove(listener)

    def _notify(self, station_id: str, event_type: str, data: dict[str, Any]) -> None:
        for listener in list(self._watch_listeners):
            listener(station_id, event_type, data)

    def _apply_interval(self) -> None:
        self.update_interval = self._fast if self.watches else self._normal

    async def async_set_watch(self, station_id: str, target: str | None) -> None:
        """Arm (``target``) or clear (``None``) the alarm of a station."""
        if target is None:
            self.watches.pop(station_id, None)
        else:
            self.watches[station_id] = Watch(
                target, dt_util.utcnow() + self._watch_timeout
            )
        self._apply_interval()
        self.async_update_listeners()
        if target is not None:
            await self.async_request_refresh()

    def _expire_watches(self) -> None:
        now = dt_util.utcnow()
        for station_id, watch in list(self.watches.items()):
            if watch.expires_at <= now:
                del self.watches[station_id]
                self._notify(station_id, EVENT_EXPIRED, {"connector_type": watch.target})

    def _check_watches(self, data: dict[str, StationStatus]) -> None:
        for station_id, watch in list(self.watches.items()):
            status = data.get(station_id)
            if status is None:
                continue
            if watch.target == WATCH_ANY:
                free = status.available
            else:
                group = next(
                    (g for g in status.groups if g.connector_type == watch.target), None
                )
                free = group.available if group else None
            if free:
                del self.watches[station_id]
                self._notify(
                    station_id,
                    EVENT_FREE,
                    {"connector_type": watch.target, "available": free},
                )

    def _check_changes(self, data: dict[str, StationStatus]) -> None:
        """Fire ``changed`` when the known free count differs from the last poll."""
        for station_id, status in data.items():
            current = status.available
            previous = self._last_available.get(station_id)
            self._last_available[station_id] = current
            if previous is None or current is None or previous == current:
                continue
            self._notify(
                station_id,
                EVENT_CHANGED,
                {
                    "available": current,
                    "previous": previous,
                    "total": status.total,
                    "connectors": {
                        g.connector_type: g.available for g in status.groups
                    },
                },
            )

    async def _async_update_data(self) -> dict[str, StationStatus]:
        self._expire_watches()
        self._apply_interval()
        ids = self.station_ids
        if not ids:
            return {}
        try:
            data = await self.provider.get_statuses(ids)
        except ProviderAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except ProviderConnectionError as err:
            raise UpdateFailed(str(err)) from err
        self.last_fetched = dt_util.utcnow()
        self._check_changes(data)
        self._check_watches(data)
        self._apply_interval()
        return data
