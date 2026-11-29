"""Google Places API (New) provider using EV charge options."""

from __future__ import annotations

import asyncio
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

BASE_URL = "https://places.googleapis.com/v1"
TIMEOUT = 30
CHARGER_TYPE = "electric_vehicle_charging_station"
SEARCH_MASK = "places.id,places.displayName,places.formattedAddress,places.location"


class GooglePlacesProvider(Provider):
    """Provider using Google Places EV connector aggregation (paid API key)."""

    requires_api_key = True
    supports_query = True

    def __init__(self, session: ClientSession, api_key: str) -> None:
        self._session = session
        self._api_key = api_key

    async def _request(
        self,
        method: str,
        path: str,
        field_mask: str,
        body: dict[str, Any] | None = None,
    ) -> Any:
        headers = {"X-Goog-Api-Key": self._api_key, "X-Goog-FieldMask": field_mask}
        try:
            async with asyncio.timeout(TIMEOUT):
                resp = await self._session.request(
                    method, f"{BASE_URL}{path}", headers=headers, json=body
                )
                if resp.status in (400, 401, 403):
                    # Invalid keys are reported as 400 API_KEY_INVALID.
                    text = await resp.text()
                    if resp.status != 400 or "API_KEY" in text or "API key" in text:
                        raise ProviderAuthError(text[:200])
                    raise ProviderConnectionError(f"Bad request: {text[:200]}")
                if resp.status == 404:
                    return None
                resp.raise_for_status()
                return await resp.json()
        except (ClientError, TimeoutError, ValueError) as err:
            raise ProviderConnectionError(str(err)) from err

    async def validate(self) -> None:
        await self._request(
            "POST",
            "/places:searchText",
            "places.id",
            {"textQuery": "EV charging", "pageSize": 1},
        )

    async def search_stations(
        self,
        latitude: float,
        longitude: float,
        radius_m: int,
        query: str | None = None,
    ) -> list[Station]:
        circle = {
            "center": {"latitude": latitude, "longitude": longitude},
            "radius": float(min(radius_m, 50000)),
        }
        if query:
            data = await self._request(
                "POST",
                "/places:searchText",
                SEARCH_MASK,
                {
                    "textQuery": query,
                    "includedType": CHARGER_TYPE,
                    "strictTypeFiltering": True,
                    "locationBias": {"circle": circle},
                    "pageSize": 20,
                },
            )
        else:
            data = await self._request(
                "POST",
                "/places:searchNearby",
                SEARCH_MASK,
                {
                    "includedTypes": [CHARGER_TYPE],
                    "maxResultCount": 20,
                    "locationRestriction": {"circle": circle},
                },
            )
        stations = []
        for place in (data or {}).get("places", []):
            loc = place.get("location") or {}
            if "latitude" not in loc:
                continue
            stations.append(
                Station(
                    station_id=place["id"],
                    name=(place.get("displayName") or {}).get("text", place["id"]),
                    latitude=loc["latitude"],
                    longitude=loc["longitude"],
                    address=place.get("formattedAddress"),
                    distance_m=distance_m(
                        latitude, longitude, loc["latitude"], loc["longitude"]
                    ),
                )
            )
        return sorted(stations, key=lambda s: s.distance_m or 0)

    async def get_statuses(self, station_ids: list[str]) -> dict[str, StationStatus]:
        results = await asyncio.gather(
            *(
                self._request("GET", f"/places/{sid}", "id,evChargeOptions")
                for sid in station_ids
            )
        )
        return {
            sid: parse_status(sid, place)
            for sid, place in zip(station_ids, results, strict=True)
            if place
        }


def parse_status(station_id: str, place: dict[str, Any]) -> StationStatus:
    """Convert a Places response with ``evChargeOptions`` to a status."""
    groups: dict[str, ConnectorGroup] = {}
    stamps = []
    for agg in (place.get("evChargeOptions") or {}).get("connectorAggregation", []):
        key = normalize_connector(agg.get("type"))
        count = int(agg.get("count", 0))
        available = agg.get("availableCount")
        out = agg.get("outOfServiceCount")
        group = groups.setdefault(key, ConnectorGroup(key, 0, None, None, None, None))
        group.total += count
        power = agg.get("maxChargeRateKw")
        if power is not None and (
            group.max_power_kw is None or power > group.max_power_kw
        ):
            group.max_power_kw = power
        if available is not None or out is not None:
            avail = int(available or 0)
            oos = int(out or 0)
            group.available = (group.available or 0) + avail
            group.out_of_order = (group.out_of_order or 0) + oos
            group.occupied = (group.occupied or 0) + max(count - avail - oos, 0)
        if stamp := agg.get("availabilityLastUpdateTime"):
            if parsed := dt_util.parse_datetime(stamp):
                stamps.append(parsed)
    return StationStatus(
        station_id,
        sorted(groups.values(), key=lambda g: g.connector_type),
        max(stamps, default=None),
    )
