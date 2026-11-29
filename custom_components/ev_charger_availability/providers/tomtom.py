"""TomTom provider: Search API (EV stations) + Charging Availability API.

Stations are identified by their ``chargingAvailability`` id. Only stations that
TomTom has availability data for (an id in ``dataSources``) can be added.
"""

from __future__ import annotations

import asyncio
from typing import Any

from aiohttp import ClientError, ClientSession

from ..models import ConnectorGroup, Station, StationStatus, distance_m
from .base import (
    Provider,
    ProviderAuthError,
    ProviderConnectionError,
)
from .connectors import normalize_connector

BASE_URL = "https://api.tomtom.com/search/2"
TIMEOUT = 30
EV_CATEGORY = "7309"
MAX_RESULTS = 100


class TomTomProvider(Provider):
    """Provider using TomTom Search and Charging Availability (API key)."""

    requires_api_key = True
    supports_query = True

    def __init__(self, session: ClientSession, api_key: str) -> None:
        self._session = session
        self._api_key = api_key

    async def _get(self, path: str, params: dict[str, Any]) -> Any:
        try:
            async with asyncio.timeout(TIMEOUT):
                resp = await self._session.get(
                    f"{BASE_URL}{path}", params={**params, "key": self._api_key}
                )
                if resp.status in (401, 403):
                    raise ProviderAuthError(f"HTTP {resp.status}")
                if resp.status == 404:
                    return None
                resp.raise_for_status()
                return await resp.json()
        except (ClientError, TimeoutError, ValueError) as err:
            raise ProviderConnectionError(str(err)) from err

    async def validate(self) -> None:
        await self._get(
            "/nearbySearch/.json",
            {"lat": 50.11, "lon": 8.68, "radius": 100, "categorySet": EV_CATEGORY, "limit": 1},
        )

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
