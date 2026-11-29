"""Provider interface."""

from __future__ import annotations

from abc import ABC, abstractmethod

from ..models import Station, StationStatus


class ProviderError(Exception):
    """Base class for provider errors."""


class ProviderConnectionError(ProviderError):
    """The provider could not be reached or returned an unexpected answer."""


class ProviderAuthError(ProviderError):
    """The credentials were rejected."""


class Provider(ABC):
    """A charging data service."""

    #: Whether the provider needs an API key.
    requires_api_key = False
    #: Whether the provider supports free-text search.
    supports_query = False

    @abstractmethod
    async def validate(self) -> None:
        """Raise ``ProviderAuthError``/``ProviderConnectionError`` if unusable."""

    @abstractmethod
    async def search_stations(
        self,
        latitude: float,
        longitude: float,
        radius_m: int,
        query: str | None = None,
    ) -> list[Station]:
        """Return stations around a location sorted by distance."""

    @abstractmethod
    async def get_statuses(
        self, station_ids: list[str]
    ) -> dict[str, StationStatus]:
        """Return the status of the given stations.

        Stations that cannot be resolved are omitted from the result.
        """
