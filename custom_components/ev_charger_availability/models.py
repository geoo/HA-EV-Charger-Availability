"""Provider-independent data models."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import StrEnum
from math import asin, cos, radians, sin, sqrt


class ChargerState(StrEnum):
    """Normalized state of a single charging point."""

    AVAILABLE = "available"
    OCCUPIED = "occupied"
    RESERVED = "reserved"
    OUT_OF_ORDER = "out_of_order"
    UNKNOWN = "unknown"


@dataclass(frozen=True, slots=True)
class Station:
    """A charging station (location) offered by a provider."""

    station_id: str
    name: str
    latitude: float
    longitude: float
    address: str | None = None
    operator: str | None = None
    # True when the provider reports live availability for this station.
    live: bool = True
    distance_m: float | None = None

    @property
    def label(self) -> str:
        """Human readable label used in selection lists."""
        parts = [self.name]
        if self.address and self.address != self.name:
            parts.append(self.address)
        label = ", ".join(parts)
        if self.operator:
            label += f" ({self.operator})"
        if self.distance_m is not None:
            label += f" – {self.distance_m:.0f} m"
        return label


@dataclass(slots=True)
class ConnectorGroup:
    """Charging points of one connector type at a station.

    ``available`` is ``None`` if the provider does not report live data.
    """

    connector_type: str
    total: int
    available: int | None = None
    occupied: int | None = None
    reserved: int | None = None
    out_of_order: int | None = None
    max_power_kw: float | None = None


@dataclass(slots=True)
class StationStatus:
    """Current availability of a station."""

    station_id: str
    groups: list[ConnectorGroup] = field(default_factory=list)
    last_updated: datetime | None = None
    # Station-level free count for providers that cannot split it per type.
    available_override: int | None = None

    @staticmethod
    def _sum(values: list[int | None]) -> int | None:
        known = [v for v in values if v is not None]
        return sum(known) if known else None

    @property
    def total(self) -> int:
        """Total number of charging points."""
        return sum(g.total for g in self.groups)

    @property
    def available(self) -> int | None:
        """Number of free charging points, ``None`` if unknown."""
        if self.available_override is not None:
            return self.available_override
        return self._sum([g.available for g in self.groups])

    @property
    def occupied(self) -> int | None:
        """Number of occupied charging points, ``None`` if unknown."""
        return self._sum([g.occupied for g in self.groups])

    @property
    def reserved(self) -> int | None:
        """Number of reserved charging points, ``None`` if unknown."""
        return self._sum([g.reserved for g in self.groups])

    @property
    def out_of_order(self) -> int | None:
        """Number of defective charging points, ``None`` if unknown."""
        return self._sum([g.out_of_order for g in self.groups])


def build_groups(
    points: list[tuple[str, ChargerState, float | None]],
) -> list[ConnectorGroup]:
    """Aggregate individual charging points ``(type, state, power_kw)`` by type."""
    groups: dict[str, ConnectorGroup] = {}
    for connector_type, state, power in points:
        group = groups.setdefault(
            connector_type,
            ConnectorGroup(connector_type, 0, 0, 0, 0, 0),
        )
        group.total += 1
        if power is not None and (
            group.max_power_kw is None or power > group.max_power_kw
        ):
            group.max_power_kw = power
        if state is ChargerState.AVAILABLE:
            group.available += 1
        elif state is ChargerState.OCCUPIED:
            group.occupied += 1
        elif state is ChargerState.RESERVED:
            group.reserved += 1
        elif state is ChargerState.OUT_OF_ORDER:
            group.out_of_order += 1
    return sorted(groups.values(), key=lambda g: g.connector_type)


def distance_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in meters."""
    dlat = radians(lat2 - lat1)
    dlon = radians(lon2 - lon1)
    a = sin(dlat / 2) ** 2 + cos(radians(lat1)) * cos(radians(lat2)) * sin(dlon / 2) ** 2
    return 6371000 * 2 * asin(sqrt(a))
