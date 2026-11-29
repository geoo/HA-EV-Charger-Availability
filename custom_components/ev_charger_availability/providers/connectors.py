"""Connector type normalization shared by providers."""

from __future__ import annotations


def normalize_connector(raw: str | None) -> str:
    """Map a provider specific connector name to one of ``CONNECTOR_LABELS``."""
    value = (raw or "").lower().replace("-", "_").replace(" ", "_")
    if "combo" in value or "ccs" in value:
        return "ccs"
    if "chademo" in value:
        return "chademo"
    if "tesla" in value or "nacs" in value:
        return "tesla"
    if "t2" in value or "type_2" in value or "type2" in value or "mennekes" in value:
        return "type2"
    if "t1" in value or "type_1" in value or "type1" in value or "j1772" in value:
        return "type1"
    if (
        "domestic" in value
        or "schuko" in value
        or "wall_outlet" in value
        or "household" in value
    ):
        return "schuko"
    return "other"
