"""Provider parsing and HTTP behaviour."""

import json
from pathlib import Path

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from custom_components.ev_charger_availability.providers.base import (
    ProviderAuthError,
)
from custom_components.ev_charger_availability.providers.google_places import (
    GooglePlacesProvider,
)
from custom_components.ev_charger_availability.providers.google_places import (
    parse_status as google_status,
)
from custom_components.ev_charger_availability.providers.mobidata_bw import (
    BASE_URL,
    MobiDataBWProvider,
)
from custom_components.ev_charger_availability.providers.nobil import (
    NobilProvider,
)
from custom_components.ev_charger_availability.providers.nobil import (
    parse_status as nobil_status,
)
from custom_components.ev_charger_availability.providers.tomtom import TomTomProvider

FIXTURES = Path(__file__).parent / "fixtures"


def _location():
    return json.loads((FIXTURES / "mobidata_location.json").read_text())


async def test_mobidata_search_and_status(hass: HomeAssistant, aioclient_mock) -> None:
    location = _location()
    static = json.loads(json.dumps(location))
    for evse in static["evses"]:
        evse["status"] = "STATIC"
    static["id"] = "999"
    aioclient_mock.get(f"{BASE_URL}/locations", json={"items": [location, static]})
    aioclient_mock.get(f"{BASE_URL}/locations/{location['id']}", json=location)
    aioclient_mock.get(f"{BASE_URL}/locations/gone", status=404)
    provider = MobiDataBWProvider(async_get_clientsession(hass))

    stations = await provider.search_stations(48.78, 9.19, 1000)
    assert {s.station_id: s.live for s in stations} == {location["id"]: True, "999": False}

    result = await provider.get_statuses([location["id"], "gone"])
    assert list(result) == [location["id"]]
    status = result[location["id"]]
    assert (status.total, status.available, status.occupied) == (2, 1, 1)
    assert status.groups[0].connector_type in {"type2", "type1", "schuko", "ccs"}


async def test_mobidata_static_station_has_unknown_availability(
    hass: HomeAssistant, aioclient_mock
) -> None:
    location = _location()
    for evse in location["evses"]:
        evse["status"] = "STATIC"
    aioclient_mock.get(f"{BASE_URL}/locations/1", json=location)
    status = (await MobiDataBWProvider(async_get_clientsession(hass)).get_statuses(["1"]))["1"]
    assert status.total == 2
    assert status.available is None


async def test_mobidata_query_filter(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(f"{BASE_URL}/locations", json={"items": [_location()]})
    provider = MobiDataBWProvider(async_get_clientsession(hass))
    assert await provider.search_stations(48.78, 9.19, 1000, "kernerplatz")
    assert not await provider.search_stations(48.78, 9.19, 1000, "nothing-like-this")


def test_google_status_aggregates_connectors() -> None:
    status = google_status(
        "abc",
        {
            "evChargeOptions": {
                "connectorAggregation": [
                    {
                        "type": "EV_CONNECTOR_TYPE_CCS_COMBO_2",
                        "maxChargeRateKw": 150,
                        "count": 4,
                        "availableCount": 1,
                        "outOfServiceCount": 1,
                        "availabilityLastUpdateTime": "2026-11-29T10:00:00Z",
                    },
                    {"type": "EV_CONNECTOR_TYPE_TYPE_2", "count": 2},
                ]
            }
        },
    )
    ccs, type2 = status.groups
    assert (ccs.connector_type, ccs.available, ccs.occupied, ccs.out_of_order) == ("ccs", 1, 2, 1)
    assert type2.available is None
    assert status.available == 1
    assert status.last_updated is not None


async def test_google_invalid_key(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.post(
        "https://places.googleapis.com/v1/places:searchText",
        status=400,
        text='{"error": {"message": "API key not valid", "details": [{"reason": "API_KEY_INVALID"}]}}',
    )
    with pytest.raises(ProviderAuthError):
        await GooglePlacesProvider(async_get_clientsession(hass), "bad").validate()


def _nobil_item(realtime: bool):
    return {
        "csmd": {
            "International_id": "NOR_00041",
            "name": "IKEA",
            "Position": "(59.87447,10.49982)",
            "Available_charging_points": 3,
            "Updated": "2011-04-15 12:19:20",
        },
        "attr": {
            "st": {"21": {"attrtypeid": "21", "trans": "Yes" if realtime else "No"}},
            "conn": {
                "1": {"4": {"trans": "Type 2"}},
                "2": {"4": {"trans": "Type 2"}},
                "3": {"4": {"trans": "CCS/Combo"}},
            },
        },
    }


def test_nobil_status_only_trusts_realtime_stations() -> None:
    live = nobil_status(_nobil_item(True))
    assert live.available == 3
    assert {g.connector_type: g.total for g in live.groups} == {"type2": 2, "ccs": 1}
    assert nobil_status(_nobil_item(False)).available is None


async def test_nobil_search(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.post(
        "https://nobil.no/api/server/search.php",
        json={"chargerstations": [_nobil_item(True)]},
    )
    stations = await NobilProvider(async_get_clientsession(hass), "k").search_stations(
        59.87, 10.5, 1000
    )
    assert [(s.station_id, s.live) for s in stations] == [("NOR_00041", True)]


TOMTOM = "https://api.tomtom.com/search/2"


async def test_tomtom_search_skips_stations_without_availability(
    hass: HomeAssistant, aioclient_mock
) -> None:
    def poi(name, lat, availability):
        result = {
            "poi": {"name": name, "brands": [{"name": "eze.network"}]},
            "address": {"freeformAddress": f"{name} street, Frankfurt"},
            "position": {"lat": lat, "lon": 8.7045},
        }
        if availability:
            result["dataSources"] = {"chargingAvailability": {"id": availability}}
        return result

    aioclient_mock.get(
        f"{TOMTOM}/nearbySearch/.json",
        json={"results": [poi("Static", 50.13, None), poi("Live", 50.128, "abc")]},
    )
    stations = await TomTomProvider(async_get_clientsession(hass), "k").search_stations(
        50.128, 8.7045, 500
    )
    assert [(s.station_id, s.name, s.operator) for s in stations] == [
        ("abc", "Live", "eze.network")
    ]


async def test_tomtom_status_merges_connector_variants(
    hass: HomeAssistant, aioclient_mock
) -> None:
    aioclient_mock.get(
        f"{TOMTOM}/chargingAvailability.json",
        json={
            "connectors": [
                {
                    "type": "IEC62196Type2Outlet",
                    "total": 2,
                    "availability": {
                        "current": {"available": 1, "occupied": 1, "reserved": 0, "unknown": 0, "outOfService": 0},
                        "perPowerLevel": [{"powerKW": 22.0}],
                    },
                },
                {
                    "type": "IEC62196Type2CableAttached",
                    "total": 1,
                    "availability": {
                        "current": {"available": 0, "occupied": 0, "reserved": 0, "unknown": 0, "outOfService": 1}
                    },
                },
            ]
        },
    )
    provider = TomTomProvider(async_get_clientsession(hass), "k")
    status = (await provider.get_statuses(["x"]))["x"]
    (group,) = status.groups
    assert (group.connector_type, group.total, group.available, group.occupied) == ("type2", 3, 1, 1)
    assert (group.out_of_order, group.max_power_kw) == (1, 22.0)


async def test_tomtom_empty_availability_is_omitted(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(f"{TOMTOM}/chargingAvailability.json", json={"connectors": []})
    assert await TomTomProvider(async_get_clientsession(hass), "k").get_statuses(["x"]) == {}


async def test_tomtom_rejected_key(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(f"{TOMTOM}/nearbySearch/.json", status=403)
    with pytest.raises(ProviderAuthError):
        await TomTomProvider(async_get_clientsession(hass), "bad").validate()


def _tomtom_two_keys(aioclient_mock, first, second, path="/nearbySearch/.json"):
    aioclient_mock.get(f"{TOMTOM}{path}?key=k1", **first)
    aioclient_mock.get(f"{TOMTOM}{path}?key=k2", **second)


@pytest.mark.parametrize("status", [403, 429])
async def test_tomtom_rotates_to_next_key(hass: HomeAssistant, aioclient_mock, status) -> None:
    _tomtom_two_keys(
        aioclient_mock, {"status": status}, {"json": {"results": []}}
    )
    provider = TomTomProvider(async_get_clientsession(hass), "k1\nk2")
    assert await provider.search_stations(50.1, 8.7, 500) == []
    assert [c[1].query["key"] for c in aioclient_mock.mock_calls] == ["k1", "k2"]

    # The failed key is skipped on following calls.
    await provider.search_stations(50.1, 8.7, 500)
    assert [c[1].query["key"] for c in aioclient_mock.mock_calls] == ["k1", "k2", "k2"]


async def test_tomtom_key_is_retried_after_cooldown(
    hass: HomeAssistant, aioclient_mock, freezer
) -> None:
    from datetime import timedelta

    _tomtom_two_keys(aioclient_mock, {"status": 429}, {"json": {"results": []}})
    provider = TomTomProvider(async_get_clientsession(hass), "k1, k2")
    await provider.search_stations(50.1, 8.7, 500)
    freezer.tick(timedelta(minutes=16))
    aioclient_mock.clear_requests()
    _tomtom_two_keys(aioclient_mock, {"json": {"results": []}}, {"json": {"results": []}})
    await provider.search_stations(50.1, 8.7, 500)
    assert [c[1].query["key"] for c in aioclient_mock.mock_calls] == ["k1"]


async def test_tomtom_all_keys_rate_limited_is_not_an_auth_error(
    hass: HomeAssistant, aioclient_mock
) -> None:
    from custom_components.ev_charger_availability.providers.base import (
        ProviderConnectionError,
    )

    _tomtom_two_keys(aioclient_mock, {"status": 429}, {"status": 403})
    provider = TomTomProvider(async_get_clientsession(hass), "k1 k2")
    with pytest.raises(ProviderConnectionError):
        await provider.search_stations(50.1, 8.7, 500)


async def test_tomtom_all_keys_rejected_is_an_auth_error(
    hass: HomeAssistant, aioclient_mock
) -> None:
    _tomtom_two_keys(aioclient_mock, {"status": 403}, {"status": 401})
    provider = TomTomProvider(async_get_clientsession(hass), "k1,k2")
    with pytest.raises(ProviderAuthError):
        await provider.search_stations(50.1, 8.7, 500)


async def test_tomtom_validate_requires_every_key_to_be_valid(
    hass: HomeAssistant, aioclient_mock
) -> None:
    _tomtom_two_keys(aioclient_mock, {"json": {"results": []}}, {"status": 403})
    with pytest.raises(ProviderAuthError):
        await TomTomProvider(async_get_clientsession(hass), "k1\nk2").validate()

    aioclient_mock.clear_requests()
    _tomtom_two_keys(aioclient_mock, {"json": {"results": []}}, {"status": 429})
    await TomTomProvider(async_get_clientsession(hass), "k1\nk2").validate()


def test_split_keys_handles_separators_and_duplicates() -> None:
    from custom_components.ev_charger_availability.providers.tomtom import split_keys

    assert split_keys(" a,b;c\n\nb  d ") == ["a", "b", "c", "d"]
    assert split_keys(None) == []
