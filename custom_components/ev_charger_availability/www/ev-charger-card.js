const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);

const TEXT = {
  en: {
    now: "just now",
    updated: "Last update",
    refresh: "Update now",
    refreshing: "Updating…",
    refreshFailed: "Update failed",
  },
  de: {
    now: "gerade eben",
    updated: "Letzte Aktualisierung",
    refresh: "Jetzt aktualisieren",
    refreshing: "Wird aktualisiert…",
    refreshFailed: "Aktualisierung fehlgeschlagen",
  },
};

function relativeTime(date, lang) {
  const t = TEXT[(lang || "en").slice(0, 2)] || TEXT.en;
  const seconds = Math.round((Date.now() - date.getTime()) / 1000);
  if (seconds < 60) return t.now;
  const rtf = new Intl.RelativeTimeFormat(lang || "en", { numeric: "always" });
  if (seconds < 3600) return rtf.format(-Math.floor(seconds / 60), "minute");
  if (seconds < 86400) return rtf.format(-Math.floor(seconds / 3600), "hour");
  return rtf.format(-Math.floor(seconds / 86400), "day");
}

class EvChargerCard extends HTMLElement {
  static getStubConfig(hass) {
    const entity = Object.keys(hass.states).find(
      (id) => id.startsWith("sensor.") && hass.states[id].attributes.connectors
    );
    return { entity: entity || "" };
  }

  connectedCallback() {
    // Re-render so "x minutes ago" keeps counting between state updates.
    this._timer = setInterval(() => this._hass && this._render(), 30000);
  }

  disconnectedCallback() {
    clearInterval(this._timer);
  }

  setConfig(config) {
    if (!config.entity) {
      throw new Error("Please define an entity (the 'Free chargers' sensor).");
    }
    this._config = config;
    if (!this.shadowRoot) {
      this.attachShadow({ mode: "open" });
    }
  }

  set hass(hass) {
    this._hass = hass;
    this._render();
  }

  getCardSize() {
    return 3;
  }

  _render() {
    const stateObj = this._hass.states[this._config.entity];
    if (!stateObj) {
      this.shadowRoot.innerHTML = `<ha-card><div class="msg" style="padding:16px">Entity not found: ${esc(this._config.entity)}</div></ha-card>`;
      return;
    }
    const attrs = stateObj.attributes;
    const known = !["unknown", "unavailable"].includes(stateObj.state);
    const total = attrs.total ?? 0;
    const name =
      this._config.name ||
      (attrs.friendly_name || "").replace(/ Free chargers$/i, "") ||
      this._config.entity;
    const free = Number(stateObj.state);
    const color = !known ? "var(--disabled-text-color)" : free > 0 ? "var(--success-color, #43a047)" : "var(--error-color, #db4437)";
    const rows = (attrs.connectors || [])
      .map((c) => {
        const dots = Array.from({ length: c.total }, (_, i) => {
          const cls = c.available == null ? "unknown" : i < c.available ? "free" : "busy";
          return `<span class="dot ${cls}"></span>`;
        }).join("");
        const power = c.max_power_kw ? ` · ${Math.round(c.max_power_kw)} kW` : "";
        const avail = c.available == null ? "?" : c.available;
        return `<div class="row"><span class="type">${esc(c.label)}${power}</span><span class="dots">${dots}</span><span class="count">${avail}/${c.total}</span></div>`;
      })
      .join("");
    const lang = this._hass.locale?.language;
    const t = TEXT[(lang || "en").slice(0, 2)] || TEXT.en;
    // Time of the last successful fetch from the provider, not of the last charger change.
    const fetched = attrs.last_fetched ? new Date(attrs.last_fetched) : null;
    const foot = fetched
      ? `${esc(t.updated)}: ${esc(relativeTime(fetched, lang))}`
      : "";
    const refreshStatus = this._refreshError
      ? `<span class="error" role="status">${esc(t.refreshFailed)}</span>`
      : "";
    this.shadowRoot.innerHTML = `
      <style>
        .wrap { padding: 16px; }
        .head { display: flex; justify-content: space-between; align-items: center; }
        .name { font-size: 1.1em; font-weight: 500; }
        .big { font-size: 2em; font-weight: 600; color: ${color}; }
        .row { display: flex; align-items: center; gap: 8px; margin-top: 8px; }
        .type { flex: 0 0 9em; }
        .dots { flex: 1; display: flex; flex-wrap: wrap; gap: 4px; }
        .dot { width: 12px; height: 12px; border-radius: 50%; }
        .free { background: var(--success-color, #43a047); }
        .busy { background: var(--error-color, #db4437); }
        .unknown { background: var(--disabled-text-color, #9e9e9e); }
        .count { min-width: 3em; text-align: right; }
        .foot { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; margin-top: 12px; font-size: 0.8em; color: var(--secondary-text-color); }
        .refresh { border: 0; padding: 4px 8px; border-radius: 4px; background: transparent; color: var(--primary-color); font: inherit; cursor: pointer; }
        .refresh:hover { background: var(--secondary-background-color); }
        .refresh:disabled { opacity: 0.6; cursor: default; }
        .error { color: var(--error-color, #db4437); }
      </style>
      <ha-card>
        <div class="wrap">
          <div class="head">
            <span class="name">${esc(name)}</span>
            <span class="big">${known ? `${free}/${total}` : "?"}</span>
          </div>
          ${rows}
          <div class="foot">
            <span>${foot}</span>
            <button class="refresh" type="button" ${this._refreshing ? "disabled" : ""}>
              ${esc(this._refreshing ? t.refreshing : t.refresh)}
            </button>
            ${refreshStatus}
          </div>
        </div>
      </ha-card>`;
    this.shadowRoot.querySelector(".refresh").addEventListener("click", () => {
      this._refresh();
    });
  }

  async _refresh() {
    if (this._refreshing) return;
    this._refreshing = true;
    this._refreshError = false;
    this._render();
    try {
      await this._hass.callService("homeassistant", "update_entity", {
        entity_id: this._config.entity,
      });
    } catch (error) {
      console.error("Failed to refresh EV charger availability", error);
      this._refreshError = true;
    } finally {
      this._refreshing = false;
      this._render();
    }
  }
}

customElements.define("ev-charger-card", EvChargerCard);
window.customCards = window.customCards || [];
window.customCards.push({
  type: "ev-charger-card",
  name: "EV Charger Availability",
  description: "Free charging points of a station, by connector type.",
});
