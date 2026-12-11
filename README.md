# EV Charger Availability for Home Assistant

Shows how many EV charging points are free at a charging station, live, as Home Assistant entities and a Lovelace card.

A **provider** (data service) is added as an integration entry; **charging stations** are added to it as sub-entries (*Add charging station*), found by a location/radius search.

## Providers

| Provider | Region | Key | Live data |
|---|---|---|---|
| MobiData BW / Mobilithek (OCPDB, German National Access Point) | Germany (strongest in Baden-Württemberg, also other regions) | none | per charging point, for operators that deliver live data (EnBW, chargecloud, Tesla, …) |
| NOBIL | Nordic countries | [free key](https://nobil.no) | station-level free count, only for stations flagged "real-time" |
| Google Places | global | API key (paid beyond the free tier) | per connector type |
| TomTom | Europe/global | [API key](https://developer.tomtom.com) (free tier; check TomTom's terms) | per connector type, only for stations TomTom has availability for |

When searching, "Only stations with live availability" is on by default, because many registered stations (e.g. Bundesnetzagentur register) are static only.

### Several TomTom API keys

For TomTom you can enter **several API keys**, one per line (commas and spaces also work). Keys are tried in the order you entered them:

- A key that is **rejected** (HTTP 401/403) is set aside for 1 hour, a key that is **over its limit** (HTTP 429) for 15 minutes; the next key is used meanwhile. The first key takes over again once its time is up.
- If every key is rate limited, the entities become unavailable until a key works again. If every key is rejected, Home Assistant asks you to re-authenticate.
- When adding the provider, every key must be accepted by TomTom (a key that is only over its limit is fine).
- Change the keys later under *Settings → Devices & services → EV Charger Availability → ⋮ → Reconfigure*.

Using several keys is meant for spreading the usage of your own free keys. Check TomTom's terms before you rely on it.

## Entities (one device per station)

- `sensor` **Free chargers** – free charging points; attributes: `total`, `occupied`, `reserved`, `out_of_order`, `last_updated` (time reported by the provider), `last_fetched` (time of the last successful poll), `connectors`
- `sensor` **Free <type> chargers** – one per connector type (CCS, Type 2, CHAdeMO, …) with `total`, `max_power_kw`, …
- `button` **Update now** – request an immediate refresh of all stations under the provider
- `binary_sensor` **Charger available** – on if at least one is free
- `select` **Alarm: notify when free** – arm an alarm for *Any connector* or one connector type (e.g. Type 2)
- `event` **Alarm** – fires `free` (with `connector_type` and `available`) or `expired`
- `event` **Free chargers changed** – fires `changed` whenever the number of free charging points differs from the previous poll; attributes `available`, `previous`, `total` and `connectors` (free count per connector type). Not fired on the first poll after startup, nor when the count is unknown

A charging point (EVSE) with several connectors is counted once, under its strongest connector. Unknown availability is `unknown`, never `0`.

## Alarm: notify me when a charger is free

Select a connector type in the station's **Alarm** select. While an alarm is armed, the provider is polled at the *fast update interval* (default 2 min; see the entry's options). The alarm fires **once**: when the watched type has a free charging point (immediately, if one already is), the event entity fires `free` and the select returns to *Off*, and polling returns to the normal interval. It also switches off by itself after the *alarm time limit* (default 60 min) and fires `expired`.

Fast polling applies to all stations of the same provider. Mind your provider's request limits (e.g. TomTom: one request per station per poll).

```yaml
automation:
  - alias: Charger alarm
    triggers:
      - trigger: state
        entity_id: event.<station>_alarm
    actions:
      - choose:
          - conditions: "{{ trigger.to_state.attributes.event_type == 'free' }}"
            sequence:
              - action: notify.mobile_app_<phone>
                data:
                  message: >-
                    A {{ '' if trigger.to_state.attributes.connector_type == 'any'
                    else trigger.to_state.attributes.connector_type ~ ' ' }}charger is free
          - conditions: "{{ trigger.to_state.attributes.event_type == 'expired' }}"
            sequence:
              - action: notify.mobile_app_<phone>
                data:
                  message: "The charger alarm expired without a free charger"
```

Armed alarms are not restored after a Home Assistant restart.

## Event: free chargers changed

Each station has a **Free chargers changed** event entity that fires `changed` every time the number of free charging points differs from the previous poll. Attributes:

| Attribute | Meaning |
|---|---|
| `available` | new number of free charging points |
| `previous` | number of free charging points before |
| `total` | total number of charging points |
| `connectors` | free charging points per connector type, e.g. `{type2: 1}` |

It is not fired on the first poll after startup, when the count did not change, or when the count is unknown. It can only fire as often as the provider is polled (update interval; faster while an alarm is armed), so changes that happen and revert between two polls are not seen.

```yaml
automation:
  - alias: Free chargers changed
    triggers:
      - trigger: state
        entity_id: event.<station>_free_chargers_changed
    actions:
      - action: notify.mobile_app_<phone>
        data:
          message: >-
            Free chargers: {{ trigger.to_state.attributes.previous }} →
            {{ trigger.to_state.attributes.available }}
            of {{ trigger.to_state.attributes.total }}
```

## Lovelace card

The card resource is registered automatically. It shows the free count, one row per connector type and a footer with **Last update**: when Home Assistant last successfully fetched the data from the provider (for example "2 minutes ago"), not when a charger last changed. The **Update now** button requests an immediate refresh. Both follow your Home Assistant language (English or German).

```yaml
type: custom:ev-charger-card
entity: sensor.<station>_free_chargers
name: Optional title
```

## Installation

Add this repository as a custom repository in HACS (type *Integration*), install, restart, then *Settings → Devices & services → Add integration → EV Charger Availability*. The update interval (default 5 min) is under the entry's options.

## Development

```bash
uv venv --python 3.14 .venv && uv pip install --python .venv/bin/python -r requirements_test.txt
.venv/bin/python -m pytest
.venv/bin/ruff check .
```

## Limitations

- NOBIL per-connector real-time status (Enova WebSocket stream) is not implemented.
- NOBIL, Google Places and TomTom parsing is based on the API documentation and fixtures; the NOBIL and Google ones have not been run against live keys.
- TomTom uses one availability request per station and refresh; keep the update interval and station count within your plan's daily limit.
- Availability freshness depends on the operator; see the `last_updated` attribute.
