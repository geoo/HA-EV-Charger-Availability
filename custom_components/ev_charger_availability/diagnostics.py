"""Diagnostics."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.core import HomeAssistant

from . import ChargerConfigEntry
from .const import CONF_API_KEY

TO_REDACT = {CONF_API_KEY}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ChargerConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a provider entry."""
    return {
        "entry": async_redact_data(dict(entry.data), TO_REDACT),
        "options": dict(entry.options),
        "stations": {
            sub.subentry_id: dict(sub.data) for sub in entry.subentries.values()
        },
        "status": {
            sid: asdict(status) for sid, status in entry.runtime_data.data.items()
        },
    }
