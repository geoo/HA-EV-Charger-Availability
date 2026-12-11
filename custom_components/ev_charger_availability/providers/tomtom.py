"""TomTom provider: Search API (EV stations) + Charging Availability API.

Stations are identified by their ``chargingAvailability`` id. Only stations that
TomTom has availability data for (an id in ``dataSources``) can be added.
"""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import datetime, timedelta
from typing import Any

from aiohttp import ClientError, ClientSession
from homeassistant.util import dt as dt_util

from ..models import ConnectorGroup, Station, StationStatus, distance_m
from .base import (
    Provider,
    ProviderAuthError,
    ProviderConnectionError,
)
from .connectors import normalize_connector

_LOGGER = logging.getLogger(__name__)

BASE_URL = "https://api.tomtom.com/search/2"
TIMEOUT = 30
EV_CATEGORY = "7309"
MAX_RESULTS = 100
RATE_LIMIT_COOLDOWN = timedelta(minutes=15)
REJECTED_COOLDOWN = timedelta(hours=1)


def split_keys(value: str | None) -> list[str]:
    """Split a user supplied key list (newline, comma, semicolon or space separated)."""
    keys: list[str] = []
    for part in re.split(r"[\s,;]+", value or ""):
        if part and part not in keys:
            keys.append(part)
    return keys


class TomTomProvider(Provider):
    """Provider using TomTom Search and Charging Availability.

    Several API keys can be given. A key that is rejected (401/403) or over its
    limit (429) is set aside for a while and the next key is used.
    """

    requires_api_key = True
    supports_query = True

    def __init__(self, session: ClientSession, api_key: str) -> None:
        self._session = session
        self._keys = split_keys(api_key)
        # key index -> (blocked until, rejected rather than rate limited)
        self._blocked: dict[int, tuple[datetime, bool]] = {}

    async def _fetch(self, index: int, path: str, params: dict[str, Any]) -> tuple[int, Any]:
        try:
            async with asyncio.timeout(TIMEOUT):
                resp = await self._session.get(
                    f"{BASE_URL}{path}", params={**params, "key": self._keys[index]}
                )
                if resp.status in (401, 403, 404, 429):
                    return resp.status, None
                resp.raise_for_status()
                return resp.status, await resp.json()
        except (ClientError, TimeoutError, ValueError) as err:
            raise ProviderConnectionError(str(err)) from err

    async def _get(self, path: str, params: dict[str, Any]) -> Any:
        count = len(self._keys)
        if not count:
            raise ProviderAuthError("No API key configured")
        now = dt_util.utcnow()
        for index in range(count):
            blocked = self._blocked.get(index)
            if blocked and blocked[0] > now:
                continue
            status, data = await self._fetch(index, path, params)
            if status in (401, 403, 429):
                rejected = status != 429
                if index not in self._blocked or self._blocked[index][0] <= now:
                    _LOGGER.warning(
                        "TomTom API key %d of %d was %s (HTTP %d)%s",
                        index + 1,
                        count,
                        "rejected" if rejected else "rate limited",
                        status,
                        ", trying the next key" if count > 1 else "",
                    )
                cooldown = REJECTED_COOLDOWN if rejected else RATE_LIMIT_COOLDOWN
                self._blocked[index] = (now + cooldown, rejected)
                continue
            self._blocked.pop(index, None)
            return data
        if all(self._blocked.get(i, (now, False))[1] for i in range(count)):
            raise ProviderAuthError("All TomTom API keys were rejected")
        raise ProviderConnectionError("All TomTom API keys are rate limited or rejected")

    async def validate(self) -> None:
        """Every key must be accepted; being over the limit does not count as invalid."""
        if not self._keys:
            raise ProviderAuthError("No API key configured")
        params = {"lat": 50.11, "lon": 8.68, "radius": 100, "categorySet": EV_CATEGORY, "limit": 1}
        for index in range(len(self._keys)):
            status, _ = await self._fetch(index, "/nearbySearch/.json", params)
            if status in (401, 403):
                raise ProviderAuthError(f"API key {index + 1} was rejected")

    async def search_stations(
        self,
        latitude: float,
        longitude: float,
        radius_m: int,
        query: str | None = None,
    ) -> list[Station]:
        params = {
            "lat": latitude,
            "lon": longitude,
            "radius": radius_m,
            "categorySet": EV_CATEGORY,
            "limit": MAX_RESULTS,
        }
        if query:
            data = await self._get(f"/poiSearch/{query}.json", params)
        else:
            data = await self._get("/nearbySearch/.json", params)
        stations = []
        for result in (data or {}).get("results", []):
            availability_id = (
                (result.get("dataSources") or {}).get("chargingAvailability") or {}
            ).get("id")
            pos = result.get("position") or {}
            if not availability_id or "lat" not in pos:
                continue
            poi = result.get("poi") or {}
            brands = poi.get("brands") or []
            address = (result.get("address") or {}).get("freeformAddress")
            stations.append(
                Station(
                    station_id=availability_id,
                    name=poi.get("name") or address or availability_id,
                    latitude=pos["lat"],
                    longitude=pos["lon"],
                    address=address,
                    operator=brands[0].get("name") if brands else None,
                    distance_m=distance_m(latitude, longitude, pos["lat"], pos["lon"]),
                )
            )
        return sorted(stations, key=lambda s: s.distance_m or 0)

    async def get_statuses(self, station_ids: list[str]) -> dict[str, StationStatus]:
        results = await asyncio.gather(
            *(
                self._get(
                    "/chargingAvailability.json", {"chargingAvailability": sid}
                )
                for sid in station_ids
            )
        )
        return {
            sid: parse_status(sid, data)
            for sid, data in zip(station_ids, results, strict=True)
            if data and data.get("connectors")
        }


def parse_status(station_id: str, data: dict[str, Any]) -> StationStatus:
    """Convert a chargingAvailability response; merges connector variants per type."""
    groups: dict[str, ConnectorGroup] = {}
    for item in data.get("connectors") or []:
        key = normalize_connector(item.get("type"))
        group = groups.setdefault(key, ConnectorGroup(key, 0, 0, 0, 0, 0))
        group.total += int(item.get("total", 0))
        current = (item.get("availability") or {}).get("current") or {}
        group.available += int(current.get("available", 0))
        group.occupied += int(current.get("occupied", 0))
        group.reserved += int(current.get("reserved", 0))
        group.out_of_order += int(current.get("outOfService", 0))
        for level in (item.get("availability") or {}).get("perPowerLevel") or []:
            power = level.get("powerKW")
            if power is not None and (
                group.max_power_kw is None or power > group.max_power_kw
            ):
                group.max_power_kw = power
    return StationStatus(station_id, sorted(groups.values(), key=lambda g: g.connector_type))
