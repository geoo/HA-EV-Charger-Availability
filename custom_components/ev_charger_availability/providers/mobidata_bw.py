"""MobiData BW OCPDB provider (Mobilithek / German National Access Point).

Public, key-less OCPI-like API aggregating AFIR dynamic data from many
German operators (EnBW, chargecloud, Tesla, ...). Coverage is strongest in
Baden-Württemberg but includes other regions; per-station availability depends
on whether the operator delivers live data.
"""

from __future__ import annotations

import asyncio
from datetime import datetime
from typing import Any

from aiohttp import ClientError, ClientSession
from homeassistant.util import dt as dt_util

from ..models import (
    ChargerState,
    Station,
    StationStatus,
    build_groups,
    distance_m,
)
from .base import Provider, ProviderConnectionError
from .connectors import normalize_connector

BASE_URL = "https://api.mobidata-bw.de/ocpdb/api/public/v1"
TIMEOUT = 30

STATE_MAP = {
    "AVAILABLE": ChargerState.AVAILABLE,
    "CHARGING": ChargerState.OCCUPIED,
    "BLOCKED": ChargerState.OCCUPIED,
    "RESERVED": ChargerState.RESERVED,
    "INOPERATIVE": ChargerState.OUT_OF_ORDER,
    "OUTOFORDER": ChargerState.OUT_OF_ORDER,
    "UNKNOWN": ChargerState.UNKNOWN,
    "STATIC": ChargerState.UNKNOWN,
}
# Charging points that do not (yet/anymore) exist are not counted.
IGNORED_STATES = {"PLANNED", "REMOVED"}


class MobiDataBWProvider(Provider):
    """Provider using the MobiData BW OCPDB public API."""

    supports_query = True

    def __init__(self, session: ClientSession) -> None:
        self._session = session

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        try:
            async with asyncio.timeout(TIMEOUT):
                resp = await self._session.get(f"{BASE_URL}{path}", params=params)
                if resp.status == 404:
                    return None
                resp.raise_for_status()
                return await resp.json()
        except (ClientError, TimeoutError, ValueError) as err:
            raise ProviderConnectionError(str(err)) from err

    async def validate(self) -> None:
        await self._get("/sources")

    async def search_stations(
        self,
        latitude: float,
        longitude: float,
        radius_m: int,
        query: str | None = None,
    ) -> list[Station]:
        data = await self._get(
            "/locations",
            {"lat": latitude, "lon": longitude, "radius": radius_m, "limit": 500},
        )
        stations = []
        needle = query.lower() if query else None
        for loc in (data or {}).get("items", []):
            station = _parse_station(loc, latitude, longitude)
            if station is None:
                continue
            if needle and needle not in " ".join(
                filter(None, [station.name, station.address, station.operator])
            ).lower():
                continue
            stations.append(station)
        return sorted(stations, key=lambda s: s.distance_m or 0)

    async def get_statuses(self, station_ids: list[str]) -> dict[str, StationStatus]:
        results = await asyncio.gather(
            *(self._get(f"/locations/{sid}") for sid in station_ids)
        )
        return {
            sid: _parse_status(sid, loc)
            for sid, loc in zip(station_ids, results, strict=True)
            if loc
        }


def _parse_station(
    loc: dict[str, Any], latitude: float, longitude: float
) -> Station | None:
    coords = loc.get("coordinates") or {}
    if "latitude" not in coords or "longitude" not in coords:
        return None
    evses = loc.get("evses") or []
    address = ", ".join(
        filter(
            None,
            [
                loc.get("address"),
                " ".join(filter(None, [loc.get("postal_code"), loc.get("city")])),
            ],
        )
    )
    operator = (loc.get("operator") or {}).get("name")
    return Station(
        station_id=str(loc["id"]),
        name=loc.get("name") or loc.get("address") or operator or str(loc["id"]),
        latitude=float(coords["latitude"]),
        longitude=float(coords["longitude"]),
        address=address or None,
        operator=operator,
        live=any(e.get("status") not in (None, "STATIC") for e in evses),
        distance_m=distance_m(
            latitude, longitude, float(coords["latitude"]), float(coords["longitude"])
        ),
    )


def _parse_status(station_id: str, loc: dict[str, Any]) -> StationStatus:
    points: list[tuple[str, ChargerState, float | None]] = []
    updated: list[datetime] = []
    for evse in loc.get("evses") or []:
        raw_state = evse.get("status")
        if raw_state in IGNORED_STATES:
            continue
        connectors = evse.get("connectors") or []
        # An EVSE serves one vehicle at a time: count it once, by its strongest connector.
        best = max(
            connectors,
            key=lambda c: c.get("max_electric_power") or 0,
            default=None,
        )
        power = (best or {}).get("max_electric_power")
        points.append(
            (
                normalize_connector((best or {}).get("standard")),
                STATE_MAP.get(raw_state, ChargerState.UNKNOWN),
                power / 1000 if power else None,
            )
        )
        stamp = evse.get("status_last_updated") or evse.get("last_updated")
        if stamp and (parsed := dt_util.parse_datetime(stamp)):
            updated.append(parsed)
    groups = build_groups(points)
    live = any(
        e.get("status") not in (None, "STATIC") for e in loc.get("evses") or []
    )
    if not live:
        for group in groups:
            group.available = group.occupied = group.reserved = None
            group.out_of_order = None
    return StationStatus(station_id, groups, max(updated, default=None))
