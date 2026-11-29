"""Charging data providers."""

from __future__ import annotations

from aiohttp import ClientSession

from ..const import (
    PROVIDER_GOOGLE,
    PROVIDER_MOBIDATA_BW,
    PROVIDER_NOBIL,
    PROVIDER_TOMTOM,
)
from .base import Provider
from .google_places import GooglePlacesProvider
from .mobidata_bw import MobiDataBWProvider
from .nobil import NobilProvider
from .tomtom import TomTomProvider

PROVIDERS = [PROVIDER_MOBIDATA_BW, PROVIDER_TOMTOM, PROVIDER_NOBIL, PROVIDER_GOOGLE]
KEYED_PROVIDERS = {PROVIDER_NOBIL, PROVIDER_GOOGLE, PROVIDER_TOMTOM}


def create_provider(
    provider: str, session: ClientSession, api_key: str | None = None
) -> Provider:
    """Instantiate a provider by its id."""
    if provider == PROVIDER_MOBIDATA_BW:
        return MobiDataBWProvider(session)
    if provider == PROVIDER_NOBIL:
        return NobilProvider(session, api_key or "")
    if provider == PROVIDER_GOOGLE:
        return GooglePlacesProvider(session, api_key or "")
    if provider == PROVIDER_TOMTOM:
        return TomTomProvider(session, api_key or "")
    raise ValueError(f"Unknown provider {provider}")
