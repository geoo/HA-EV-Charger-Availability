# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [1.0.0-beta7] - 2026-12-11

### Added
- "Update now" control on the Lovelace card and a station button entity for immediate provider refreshes.

## [1.0.0-beta6] - 2026-12-11

### Added
- TomTom: several API keys (one per line). A rejected key (401/403) or a key over its limit (429) is set aside for a while and the next key is used; keys are tried in the entered order.
- Reconfigure flow to change the API key(s) of a provider after setup.

## [1.0.0-beta5] - 2026-12-01

### Changed
- Lovelace card: "Last update" now shows when the data was last fetched from the provider instead of when a charger last changed; the "Provider status" line was removed.
- "Free chargers" sensor: new `last_fetched` attribute (time of the last successful poll, excluded from the recorder).

## [1.0.0-beta4] - 2026-11-30

### Added
- Integration icon (`brand/icon.png` and `brand/icon@2x.png`, source in `assets/icon.svg`).

## [1.0.0-beta3] - 2026-11-30

### Added
- "Free chargers changed" event entity: fires `changed` with `available`, `previous`, `total` and per-connector-type counts whenever a station's free count changes.

## [1.0.0-beta2] - 2026-11-30

### Changed
- Lovelace card: the footer shows "Last update" (last poll) and "Provider status" as relative times (for example "2 minutes ago"), in English or German.

## [1.0.0-beta1] - 2026-11-29

### Added
- Provider-based integration: a provider is the integration entry and charging stations are added to it as sub-entries, found by a location and radius search with an optional name filter and a "live only" filter.
- Providers: MobiData BW / Mobilithek (Germany, no key), TomTom (API key), NOBIL (Nordics, API key) and Google Places (API key).
- Entities per station: "Free chargers" sensor, one free-count sensor per connector type, and a "Charger available" binary sensor.
- Alarm: an "Alarm" select to arm a watch for any connector or one connector type, and an "Alarm" event entity that fires `free` or `expired`. Polling speeds up while an alarm is armed; the alarm switches off after it fires or after a time limit.
- Options: update interval, fast update interval and alarm time limit.
- Lovelace card `custom:ev-charger-card`, registered automatically.
- Re-authentication for API keys, diagnostics, and English and German translations.
- Release workflow: pushing a `v*` tag checks the manifest version, runs lint and tests, and publishes a GitHub release with `ev_charger_availability.zip`.

### Known limitations
- NOBIL per-connector real-time status is not implemented; only the station-level count is used.
- NOBIL and Google Places have not been tested against live API keys.
- Armed alarms are not restored after a Home Assistant restart.

[Unreleased]: https://github.com/geoo/HA-EV-Charger-Availability/compare/v1.0.0-beta7...HEAD
[1.0.0-beta7]: https://github.com/geoo/HA-EV-Charger-Availability/compare/v1.0.0-beta6...v1.0.0-beta7
[1.0.0-beta6]: https://github.com/geoo/HA-EV-Charger-Availability/compare/v1.0.0-beta5...v1.0.0-beta6
[1.0.0-beta5]: https://github.com/geoo/HA-EV-Charger-Availability/compare/v1.0.0-beta4...v1.0.0-beta5
[1.0.0-beta4]: https://github.com/geoo/HA-EV-Charger-Availability/compare/v1.0.0-beta3...v1.0.0-beta4
[1.0.0-beta3]: https://github.com/geoo/HA-EV-Charger-Availability/compare/v1.0.0-beta2...v1.0.0-beta3
[1.0.0-beta2]: https://github.com/geoo/HA-EV-Charger-Availability/compare/v1.0.0-beta1...v1.0.0-beta2
[1.0.0-beta1]: https://github.com/geoo/HA-EV-Charger-Availability/releases/tag/v1.0.0-beta1
