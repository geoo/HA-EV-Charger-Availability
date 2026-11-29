"""NOBIL provider (Nordic countries, https://nobil.no).

The REST API reports station-level ``Available_charging_points`` only for
stations that deliver real-time data (attribute 21 "Real-time information").
Per-connector real-time status needs Enova's separate WebSocket stream, which
is not used here.
"""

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

URL = "https://nobil.no/api/server/search.php"
TIMEOUT = 30
ATTR_CONNECTOR = "4"
ATTR_REALTIME = "21"


class NobilProvider(Provider):
    """Provider using the NOBIL v3 API (free API key from nobil.no)."""

    requires_api_key = True
    supports_query = True

    def __init__(self, session: ClientSession, api_key: str) -> None:
        self._session = session
        self._api_key = api_key

    async def _search(self, **params: Any) -> list[dict[str, Any]]:
        data = {
            "apikey": self._api_key,
            "apiversion": "3",
            "action": "search",
            "format": "json",
            **{k: str(v) for k, v in params.items()},
        }
        try:
            async with asyncio.timeout(TIMEOUT):
                resp = await self._session.post(URL, data=data)
                if resp.status in (401, 403):
                    raise ProviderAuthError(await resp.text())
                resp.raise_for_status()
                payload = await resp.json(content_type=None)
        except (ClientError, TimeoutError, ValueError) as err:
            raise ProviderConnectionError(str(err)) from err
        if not isinstance(payload, dict):
            raise ProviderConnectionError("Unexpected response")
        if "error" in payload:
            message = str(payload["error"])
            if "key" in message.lower() or "auth" in message.lower():
                raise ProviderAuthError(message)
            raise ProviderConnectionError(message)
        return payload.get("chargerstations") or []

    async def validate(self) -> None:
        await self._search(type="near", lat=59.9167, long=10.7478, distance=100, limit=1)

    async def search_stations(
        self,
        latitude: float,
        longitude: float,
        radius_m: int,
        query: str | None = None,
    ) -> list[Station]:
        raw = await self._search(
            type="near", lat=latitude, long=longitude, distance=radius_m, limit=50
        )
        stations = [_parse_station(item, latitude, longitude) for item in raw]
        needle = query.lower() if query else None
        return sorted(
            (
                s
                for s in stations
                if s and (not needle or needle in f"{s.name} {s.address}".lower())
            ),
            key=lambda s: s.distance_m or 0,
        )

    async def get_statuses(self, station_ids: list[str]) -> dict[str, StationStatus]:
        results = await asyncio.gather(
            *(self._search(type="id", id=sid) for sid in station_ids)
        )
        return {
            sid: parse_status(items[0])
            for sid, items in zip(station_ids, results, strict=True)
            if items
        }


def _position(csmd: dict[str, Any]) -> tuple[float, float] | None:
    try:
        lat, lon = csmd["Position"].strip("() ").split(",")
        return float(lat), float(lon)
    except (KeyError, ValueError, AttributeError):
        return None


def _is_live(item: dict[str, Any]) -> bool:
    realtime = (item.get("attr") or {}).get("st", {}).get(ATTR_REALTIME, {})
    return realtime.get("trans") == "Yes"


def _parse_station(
    item: dict[str, Any], latitude: float, longitude: float
) -> Station | None:
    csmd = item.get("csmd") or {}
    pos = _position(csmd)
    if pos is None or "International_id" not in csmd:
        return None
    address = ", ".join(
        filter(
            None,
            [
                " ".join(filter(None, [csmd.get("Street"), csmd.get("House_number")])).strip(),
                " ".join(filter(None, [csmd.get("Zipcode"), csmd.get("City")])),
            ],
        )
    )
    return Station(
        station_id=csmd["International_id"],
        name=csmd.get("name") or csmd["International_id"],
        latitude=pos[0],
        longitude=pos[1],
        address=address or None,
        operator=csmd.get("Owned_by") or None,
        live=_is_live(item),
        distance_m=distance_m(latitude, longitude, *pos),
    )


def _connectors(item: dict[str, Any]) -> list[dict[str, Any]]:
    conn = (item.get("attr") or {}).get("conn") or {}
    # Documented example shows a single connector inlined; real data is keyed by index.
    if any(isinstance(v, dict) and "attrtypeid" in v for v in conn.values()):
        return [conn]
    return [c for c in conn.values() if isinstance(c, dict)]


def parse_status(item: dict[str, Any]) -> StationStatus:
    """Convert a NOBIL station into a status."""
    csmd = item.get("csmd") or {}
    groups: dict[str, ConnectorGroup] = {}
    for conn in _connectors(item):
        key = normalize_connector((conn.get(ATTR_CONNECTOR) or {}).get("trans"))
        groups.setdefault(key, ConnectorGroup(key, 0)).total += 1
    updated = dt_util.parse_datetime(csmd.get("Updated") or "")
    available = csmd.get("Available_charging_points") if _is_live(item) else None
    return StationStatus(
        csmd.get("International_id", ""),
        sorted(groups.values(), key=lambda g: g.connector_type),
        updated,
        available_override=available,
    )
