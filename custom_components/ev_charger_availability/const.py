"""Constants for EV Charger Availability."""

DOMAIN = "ev_charger_availability"

CONF_PROVIDER = "provider"
CONF_API_KEY = "api_key"
CONF_STATION_ID = "station_id"
CONF_STATION_NAME = "station_name"
CONF_SCAN_INTERVAL = "scan_interval"
CONF_FAST_INTERVAL = "fast_scan_interval"
CONF_WATCH_TIMEOUT = "watch_timeout"

PROVIDER_MOBIDATA_BW = "mobidata_bw"
PROVIDER_NOBIL = "nobil"
PROVIDER_GOOGLE = "google_places"
PROVIDER_TOMTOM = "tomtom"

SUBENTRY_STATION = "station"

DEFAULT_SCAN_INTERVAL = 5  # minutes
DEFAULT_FAST_INTERVAL = 2  # minutes, while a watch is active
DEFAULT_WATCH_TIMEOUT = 60  # minutes
WATCH_OFF = "off"
WATCH_ANY = "any"
MIN_SCAN_INTERVAL = 1
DEFAULT_RADIUS = 1000  # meters

CONNECTOR_LABELS = {
    "type1": "Type 1",
    "type2": "Type 2",
    "ccs": "CCS",
    "chademo": "CHAdeMO",
    "tesla": "Tesla/NACS",
    "schuko": "Schuko",
    "other": "Other",
}

CARD_URL = f"/{DOMAIN}/ev-charger-card.js"
