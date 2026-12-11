"""Config flow and entities end to end with the MobiData BW provider."""

import json
from pathlib import Path

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.ev_charger_availability.const import DOMAIN
from custom_components.ev_charger_availability.providers.mobidata_bw import BASE_URL

LOCATION = json.loads((Path(__file__).parent / "fixtures" / "mobidata_location.json").read_text())


def _mock_api(aioclient_mock) -> None:
    aioclient_mock.get(f"{BASE_URL}/sources", json={"items": []})
    aioclient_mock.get(f"{BASE_URL}/locations", json={"items": [LOCATION]})
    aioclient_mock.get(f"{BASE_URL}/locations/{LOCATION['id']}", json=LOCATION)


async def test_provider_and_station_flow(hass: HomeAssistant, aioclient_mock) -> None:
    _mock_api(aioclient_mock)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"provider": "mobidata_bw"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]

    sub = await hass.config_entries.subentries.async_init(
        (entry.entry_id, "station"), context={"source": SOURCE_USER}
    )
    sub = await hass.config_entries.subentries.async_configure(
        sub["flow_id"],
        {
            "location": {"latitude": 48.78, "longitude": 9.19},
            "radius": 1000,
            "live_only": True,
        },
    )
    assert sub["step_id"] == "select"
    sub = await hass.config_entries.subentries.async_configure(
        sub["flow_id"], {"station": LOCATION["id"]}
    )
    assert sub["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()

    assert len(entry.subentries) == 1
    states = {s.entity_id: s for s in hass.states.async_all()}
    free = [s for s in states.values() if s.attributes.get("connectors")]
    assert len(free) == 1
    assert free[0].state == "1"
    assert free[0].attributes["total"] == 2
    binary = [s for s in states.values() if s.entity_id.startswith("binary_sensor.")]
    assert [s.state for s in binary] == ["on"]
    per_type = [
        s
        for s in states.values()
        if s.entity_id.startswith("sensor.") and "connectors" not in s.attributes
    ]
    assert len(per_type) == 1
    assert per_type[0].attributes["total"] == 2


async def test_provider_unreachable_aborts(hass: HomeAssistant, aioclient_mock) -> None:
    aioclient_mock.get(f"{BASE_URL}/sources", status=500)
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"provider": "mobidata_bw"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "cannot_connect"


async def test_setup_with_existing_station(hass: HomeAssistant, aioclient_mock) -> None:
    _mock_api(aioclient_mock)
    from homeassistant.config_entries import ConfigSubentryData

    entry = MockConfigEntry(
        domain=DOMAIN,
        title="MobiData BW",
        unique_id="mobidata_bw",
        data={"provider": "mobidata_bw"},
        subentries_data=[
            ConfigSubentryData(
                data={"station_id": LOCATION["id"], "station_name": "Kernerplatz"},
                subentry_type="station",
                title="Kernerplatz",
                unique_id=LOCATION["id"],
            )
        ],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    registry = er.async_get(hass)
    unique_ids = {e.unique_id for e in registry.entities.values()}
    assert f"mobidata_bw_{LOCATION['id']}_free" in unique_ids
    assert f"mobidata_bw_{LOCATION['id']}_any_free" in unique_ids
    # summary, one connector type, binary sensor, watch select, two events, refresh button
    assert len(unique_ids) == 7


def _location_with(statuses: list[str]) -> dict:
    location = json.loads(json.dumps(LOCATION))
    for evse, status in zip(location["evses"], statuses, strict=True):
        evse["status"] = status
    return location


async def _setup_station(hass: HomeAssistant, aioclient_mock, statuses, options=None):
    from homeassistant.config_entries import ConfigSubentryData

    aioclient_mock.get(f"{BASE_URL}/locations/{LOCATION['id']}", json=_location_with(statuses))
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="MobiData BW",
        unique_id="mobidata_bw",
        data={"provider": "mobidata_bw"},
        options=options or {},
        subentries_data=[
            ConfigSubentryData(
                data={"station_id": LOCATION["id"], "station_name": "Kernerplatz"},
                subentry_type="station",
                title="Kernerplatz",
                unique_id=LOCATION["id"],
            )
        ],
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    return entry


def _entity(hass: HomeAssistant, domain: str, key: str) -> str:
    registry = er.async_get(hass)
    return registry.async_get_entity_id(domain, DOMAIN, f"mobidata_bw_{LOCATION['id']}_{key}")


async def test_refresh_button_updates_station_status(hass: HomeAssistant, aioclient_mock) -> None:
    await _setup_station(hass, aioclient_mock, ["CHARGING", "CHARGING"])
    button_id = _entity(hass, "button", "refresh")
    free_id = _entity(hass, "sensor", "free")
    assert hass.states.get(free_id).state == "0"

    aioclient_mock.clear_requests()
    aioclient_mock.get(
        f"{BASE_URL}/locations/{LOCATION['id']}",
        json=_location_with(["AVAILABLE", "CHARGING"]),
    )
    await hass.services.async_call(
        "button", "press", {"entity_id": button_id}, blocking=True
    )
    await hass.async_block_till_done()

    assert hass.states.get(free_id).state == "1"


async def test_alarm_polls_fast_then_fires_once_and_resets(
    hass: HomeAssistant, aioclient_mock
) -> None:
    from datetime import timedelta

    entry = await _setup_station(
        hass, aioclient_mock, ["CHARGING", "CHARGING"], {"fast_scan_interval": 2}
    )
    coordinator = entry.runtime_data
    select_id = _entity(hass, "select", "watch")
    event_id = _entity(hass, "event", "watch_event")
    assert hass.states.get(select_id).state == "off"
    assert coordinator.update_interval == timedelta(minutes=5)

    await hass.services.async_call(
        "select", "select_option", {"entity_id": select_id, "option": "type2"}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get(select_id).state == "type2"
    assert coordinator.update_interval == timedelta(minutes=2)
    assert hass.states.get(event_id).attributes.get("event_type") is None

    # A charger frees up; the next poll fires the alarm and disarms.
    aioclient_mock.clear_requests()
    aioclient_mock.get(
        f"{BASE_URL}/locations/{LOCATION['id']}", json=_location_with(["AVAILABLE", "CHARGING"])
    )
    await coordinator.async_refresh()
    await hass.async_block_till_done()
    attrs = hass.states.get(event_id).attributes
    assert (attrs["event_type"], attrs["available"], attrs["connector_type"]) == ("free", 1, "type2")
    assert hass.states.get(select_id).state == "off"
    assert coordinator.update_interval == timedelta(minutes=5)


async def test_alarm_fires_immediately_if_already_free(
    hass: HomeAssistant, aioclient_mock
) -> None:
    await _setup_station(hass, aioclient_mock, ["AVAILABLE", "CHARGING"])
    select_id = _entity(hass, "select", "watch")
    await hass.services.async_call(
        "select", "select_option", {"entity_id": select_id, "option": "any"}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get(_entity(hass, "event", "watch_event")).attributes["event_type"] == "free"
    assert hass.states.get(select_id).state == "off"


async def test_alarm_expires_after_time_limit(
    hass: HomeAssistant, aioclient_mock, freezer
) -> None:
    from datetime import timedelta

    entry = await _setup_station(
        hass, aioclient_mock, ["CHARGING", "CHARGING"], {"watch_timeout": 10}
    )
    select_id = _entity(hass, "select", "watch")
    await hass.services.async_call(
        "select", "select_option", {"entity_id": select_id, "option": "any"}, blocking=True
    )
    await hass.async_block_till_done()
    assert hass.states.get(select_id).state == "any"

    freezer.tick(timedelta(minutes=11))
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get(select_id).state == "off"
    assert hass.states.get(_entity(hass, "event", "watch_event")).attributes["event_type"] == "expired"
    assert entry.runtime_data.update_interval == timedelta(minutes=5)


async def test_change_event_fires_only_when_free_count_changes(
    hass: HomeAssistant, aioclient_mock
) -> None:
    entry = await _setup_station(hass, aioclient_mock, ["CHARGING", "CHARGING"])
    coordinator = entry.runtime_data
    event_id = _entity(hass, "event", "change_event")
    # No event for the initial load.
    assert hass.states.get(event_id).attributes["event_type"] is None

    async def poll(statuses):
        aioclient_mock.clear_requests()
        aioclient_mock.get(
            f"{BASE_URL}/locations/{LOCATION['id']}", json=_location_with(statuses)
        )
        await coordinator.async_refresh()
        await hass.async_block_till_done()
        return hass.states.get(event_id)

    # Same free count (0): no event.
    assert (await poll(["CHARGING", "CHARGING"])).attributes["event_type"] is None

    state = await poll(["AVAILABLE", "CHARGING"])
    attrs = state.attributes
    assert (attrs["event_type"], attrs["available"], attrs["previous"], attrs["total"]) == (
        "changed",
        1,
        0,
        2,
    )
    assert attrs["connectors"] == {"type2": 1}
    first = state.state

    # Unchanged poll does not fire again; a real change does.
    assert (await poll(["AVAILABLE", "CHARGING"])).state == first
    assert (await poll(["AVAILABLE", "AVAILABLE"])).attributes["available"] == 2


async def test_last_fetched_attribute_tracks_each_poll(
    hass: HomeAssistant, aioclient_mock, freezer
) -> None:
    from datetime import timedelta

    entry = await _setup_station(hass, aioclient_mock, ["CHARGING", "CHARGING"])
    state = hass.states.get(
        next(s.entity_id for s in hass.states.async_all() if s.attributes.get("connectors"))
    )
    first = state.attributes["last_fetched"]
    assert first is not None

    # Same data, later poll: only the fetch time moves.
    freezer.tick(timedelta(minutes=5))
    await entry.runtime_data.async_refresh()
    await hass.async_block_till_done()
    state = hass.states.get(state.entity_id)
    assert state.attributes["last_fetched"] > first


async def test_tomtom_flow_stores_normalized_keys_and_reconfigures(
    hass: HomeAssistant, aioclient_mock
) -> None:
    tomtom = "https://api.tomtom.com/search/2/nearbySearch/.json"
    aioclient_mock.get(tomtom, json={"results": []})
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"provider": "tomtom"}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"api_key": "k1, k2\nk1"}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    entry = result["result"]
    assert entry.data["api_key"] == "k1\nk2"

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "reconfigure", "entry_id": entry.entry_id}
    )
    assert result["step_id"] == "reconfigure"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"api_key": "k3 k4"}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert entry.data["api_key"] == "k3\nk4"
