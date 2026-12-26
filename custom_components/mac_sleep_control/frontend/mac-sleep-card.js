/* Mac Sleep Control card. No other add-ons needed. */
const DOMAIN = "mac_sleep_control";
const TIMERS = [[15, "15 min"], [30, "30 min"], [60, "1 hour"], [120, "2 hours"]];

const STYLE = `
:host { --msc-on: var(--primary-color); --msc-soft: var(--secondary-background-color); }
ha-card { padding: 16px; color: var(--primary-text-color); }
.row { display: flex; align-items: center; gap: 12px; }
.grow { flex: 1; min-width: 0; }
.name { font-size: 17px; font-weight: 600; }
.sub { font-size: 12px; color: var(--secondary-text-color); line-height: 1.4; }
.badge { width: 42px; height: 42px; border-radius: 12px; background: var(--msc-soft); display: grid; place-items: center; }
.ring { width: 48px; height: 48px; border-radius: 50%; display: grid; place-items: center; position: relative; font-size: 13px; font-weight: 600; }
.ring::before { content: ""; position: absolute; inset: 0; border-radius: 50%;
  background: conic-gradient(var(--ring, var(--success-color, #43a047)) calc(var(--level, 0) * 1%), var(--divider-color) 0);
  -webkit-mask: radial-gradient(closest-side, transparent calc(100% - 4px), #000 calc(100% - 3px));
  mask: radial-gradient(closest-side, transparent calc(100% - 4px), #000 calc(100% - 3px)); }
.stats { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 8px; margin: 16px 0 8px; }
.stats b { display: block; font-size: 18px; font-weight: 600; white-space: nowrap; }
.stats span { font-size: 12px; color: var(--secondary-text-color); }
.offline .live { opacity: .5; }
section { border-top: 1px solid var(--divider-color); margin-top: 14px; padding-top: 12px; }
h3 { margin: 0; font-size: 15px; font-weight: 600; }
.head { margin-bottom: 10px; min-height: 36px; }
.grid { display: grid; gap: 8px; margin-top: 8px; }
button { font: inherit; color: var(--primary-text-color); border: 0; background: var(--msc-soft); border-radius: 12px;
  padding: 10px 6px; min-height: 44px; cursor: pointer; display: flex; flex-direction: column; align-items: center;
  justify-content: center; gap: 4px; font-size: 12px; font-weight: 500; text-align: center; min-width: 0; }
button ha-icon { --mdc-icon-size: 20px; color: var(--secondary-text-color); }
button:focus-visible, input:focus-visible { outline: 2px solid var(--msc-on); outline-offset: 2px; }
button:disabled { opacity: .45; cursor: default; }
button[aria-pressed="true"] { background: color-mix(in srgb, var(--msc-on) 24%, transparent); }
button[aria-pressed="true"] ha-icon { color: var(--msc-on); }
button.wide { flex-direction: row; justify-content: flex-start; gap: 12px; padding: 10px 12px; text-align: left; font-size: 13px; }
button.pill { min-height: 36px; padding: 6px 12px; border-radius: 999px; white-space: nowrap; }
button.sure { background: var(--error-color); color: var(--text-primary-color, #fff); }
button.sure ha-icon { color: inherit; }
.bright { background: var(--msc-soft); border-radius: 12px; padding: 10px 12px; font-size: 13px; font-weight: 500; }
.bright input { flex: 2; min-width: 0; accent-color: var(--msc-on); height: 28px; }
.error { color: var(--error-color); font-size: 12px; margin-top: 10px; }
[hidden] { display: none !important; }
`;

const el = (tag, props = {}, ...children) => {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith("on")) node.addEventListener(key.slice(2), value);
    else if (key === "class") node.className = value;
    else node.setAttribute(key, value);
  }
  node.append(...children);
  return node;
};
const icon = (name) => el("ha-icon", { icon: `mdi:${name}`, "aria-hidden": "true" });
const set = (node, text) => { if (node.textContent !== text) node.textContent = text; };

class MacSleepCard extends HTMLElement {
  static getConfigForm() {
    return {
      schema: [
        { name: "device_id", required: true, selector: { device: { integration: DOMAIN } } },
        { name: "name", selector: { text: {} } },
      ],
      computeLabel: (field) => (field.name === "device_id" ? "Mac" : "Name (optional)"),
    };
  }

  static getStubConfig(hass) {
    const found = Object.values(hass.entities).find((e) => e.platform === DOMAIN);
    return { device_id: found ? found.device_id : "" };
  }

  setConfig(config) {
    this._config = config;
    this._ids = null;
    if (this._hass) this.hass = this._hass;
  }

  getCardSize() { return 11; }

  getGridOptions() { return { columns: 12, min_columns: 6 }; }

  set hass(hass) {
    const old = this._hass;
    this._hass = hass;
    if (!this._config) return;
    if (!this._ids || old?.entities !== hass.entities) {
      this._ids = {};
      for (const e of Object.values(hass.entities)) {
        if (e.platform === DOMAIN && e.device_id === this._config.device_id) this._ids[e.translation_key] = e.entity_id;
      }
    } else if (old && Object.values(this._ids).every((id) => old.states[id] === hass.states[id])) {
      return;
    }
    if (!this._ui) this._build();
    this._update();
  }

  _state(key) { return this._hass.states[this._ids[key]]; }

  _value(key, unit = "") {
    const s = this._state(key);
    if (!s || ["unknown", "unavailable"].includes(s.state)) return "–";
    return (Number.isNaN(Number(s.state)) ? this._hass.formatEntityState(s) : Math.round(s.state)) + unit;
  }

  _time(seconds) {
    const locale = this._hass.locale;
    const hour12 = { 12: true, 24: false }[locale.time_format];
    return new Date(seconds * 1000).toLocaleTimeString(locale.language, { hour: "numeric", minute: "2-digit", ...(hour12 === undefined ? {} : { hour12 }) });
  }

  async _call(domain, service, data) {
    try {
      await this._hass.callService(domain, service, data);
      this._fail("");
    } catch (error) {
      this._fail(error.message || "That didn't work.");
    }
  }

  _fail(text) { set(this._ui.error, text); this._ui.error.hidden = !text; }
  _press(key) { return this._call("button", "press", { entity_id: this._ids[key] }); }
  _toggle(key) { return this._call("switch", "toggle", { entity_id: this._ids[key] }); }
  _more(key) {
    this.dispatchEvent(new CustomEvent("hass-more-info", { detail: { entityId: this._ids[key] }, bubbles: true, composed: true }));
  }

  /* Needs a second tap within 4 seconds. */
  _confirm(button, label, run) {
    const text = button.querySelector("span");
    const reset = () => { clearTimeout(button._timer); button._timer = null; button.classList.remove("sure"); set(text, label); };
    if (button._timer) { reset(); run(); return; }
    button.classList.add("sure");
    set(text, "Tap again");
    button._timer = setTimeout(reset, 4000);
  }

  _build() {
    const ui = (this._ui = {});
    const root = this.attachShadow({ mode: "open" });
    const button = (key, name, symbol, run, cls = "") =>
      (ui[key] = el("button", { type: "button", class: cls, onclick: run }, ...(symbol ? [icon(symbol)] : []), el("span", {}, name)));
    const wide = (key, name, symbol, run) => {
      const b = button(key, name, symbol, run, "wide");
      b.querySelector("span").replaceWith(el("span", {}, (ui[key + "Name"] = el("div", {}, name)), (ui[key + "Sub"] = el("div", { class: "sub" }))));
      return b;
    };
    const head = (key, name, ...right) =>
      el("div", { class: "row head" }, el("div", { class: "grow" }, el("h3", {}, name), (ui[key] = el("div", { class: "sub", "aria-live": "polite" }))), ...right);
    const grid = (columns, ...nodes) => el("div", { class: "grid", style: `grid-template-columns: repeat(${columns}, minmax(0, 1fr))` }, ...nodes);
    const stat = (key, name) => el("div", {}, (ui[key] = el("b")), el("span", {}, name));
    const mode = (option, name, symbol) =>
      button("mode_" + option, name, symbol, () => this._call("select", "select_option", { entity_id: this._ids.mode, option }));

    ui.slider = el("input", {
      type: "range", min: 0, max: 100, step: 1, "aria-label": "Screen brightness",
      oninput: () => { this._dragging = true; set(ui.brightText, `${ui.slider.value}%`); },
      onchange: async () => {
        await this._call("number", "set_value", { entity_id: this._ids.brightness, value: Number(ui.slider.value) });
        this._dragging = false;
        this._update();
      },
    });

    ui.missing = el("div", { class: "sub" }, "Choose a Mac in the card settings.");
    ui.body = el("div", {},
      el("div", { class: "row" },
        el("div", { class: "badge" }, icon("laptop")),
        el("div", { class: "grow" }, (ui.name = el("div", { class: "name" })), (ui.seen = el("div", { class: "sub" }))),
        (ui.ring = el("div", { class: "ring", role: "img" }))),
      el("div", { class: "live" },
        el("div", { class: "stats" }, stat("cpu", "CPU"), stat("memory", "Memory"), stat("storage", "Storage free"), stat("health", "Battery health")),
        (ui.line = el("div", { class: "sub" }))),
      el("section", {},
        head("sleepText", "Sleep", button("awakeLimit", "", "", () => this._more("awake_limit"), "pill")),
        (ui.modes = grid(3, mode("normal", "Normal", "sleep"), mode("claude", "For Claude", "robot-outline"), mode("always", "Always awake", "coffee"))),
        el("div", { class: "grid" }, wide("after", "Sleep when Claude finishes", "power-sleep", () => this._toggle("sleep_after_claude")))),
      el("section", {},
        head("timerText", "Sleep timer", button("cancel", "Cancel", "", () => this._press("cancel_sleep"), "pill")),
        grid(4, ...TIMERS.map(([minutes, name]) => button("timer" + minutes, name, "", () =>
          this._call(DOMAIN, "sleep_in", { device_id: this._config.device_id, minutes }))))),
      el("section", {},
        head("screenText", "Screen", button("screenLimit", "", "", () => this._more("screen_limit"), "pill")),
        grid(2,
          wide("keep", "Keep on", "monitor-shimmer", () => this._toggle("screen_on")),
          wide("dark", "Go dark", "brightness-2", () => {
            const now = Number(this._state("brightness")?.state);
            if (now > 0) this._before = now;
            this._call("number", "set_value", { entity_id: this._ids.brightness, value: now > 0 ? 0 : this._before || 50 });
          })),
        (ui.bright = el("div", { class: "bright row", style: "margin-top: 8px" },
          el("div", { class: "grow" }, "Brightness", (ui.brightText = el("div", { class: "sub" }))), ui.slider))),
      el("section", {},
        head("macText", "Mac"),
        (ui.actions = grid(5,
          button("lock", "Lock", "lock", () => this._press("lock")),
          button("sound", "Find", "volume-high", () => this._press("sound")),
          button("sleep", "Sleep", "power-sleep", () => this._confirm(ui.sleep, "Sleep", () => this._press("sleep"))),
          button("restart", "Restart", "restart", () => this._confirm(ui.restart, "Restart", () => this._press("restart"))),
          button("shutdown", "Turn off", "power", () => this._confirm(ui.shutdown, "Turn off", () => this._press("shutdown")))))),
      (ui.error = el("div", { class: "error", role: "alert", hidden: "" })));
    ui.card = el("ha-card", {}, ui.missing, ui.body);
    root.append(el("style", {}, STYLE), ui.card);
  }

  _update() {
    const ui = this._ui;
    const found = Boolean(this._ids.status);
    ui.missing.hidden = found;
    ui.body.hidden = !found;
    if (!found) return;

    const info = this._state("status")?.attributes || {};
    const online = this._state("online")?.state === "on";
    const known = this._state("battery_level") && this._state("battery_level").state !== "unavailable";
    const is = (key) => this._state(key)?.state === "on";
    const press = (key, on) => ui[key].setAttribute("aria-pressed", String(on));
    ui.card.classList.toggle("offline", !online);

    set(ui.name, this._config.name || this._hass.devices[this._config.device_id]?.name_by_user || this._hass.devices[this._config.device_id]?.name || "Mac");
    set(ui.seen, online ? "Online" : known ? "Offline · last known readings" : "Waiting for the Mac to connect");

    const level = Number(this._state("battery_level")?.state);
    ui.ring.hidden = !Number.isFinite(level);
    if (!ui.ring.hidden) {
      set(ui.ring, `${level}%`);
      ui.ring.setAttribute("aria-label", `Battery ${level}%`);
      ui.ring.style.setProperty("--level", level);
      ui.ring.style.setProperty("--ring", level < 20 ? "var(--error-color)" : level < 40 ? "var(--warning-color)" : "var(--success-color, #43a047)");
    }
    set(ui.cpu, this._value("cpu_usage", "%"));
    set(ui.memory, this._value("memory_used", "%"));
    set(ui.storage, this._value("storage_free", " GB"));
    set(ui.health, this._value("battery_health", "%"));
    const line = [];
    if (this._value("battery_state") !== "–") line.push(this._value("battery_state"));
    if (this._value("power_draw") !== "–") line.push(this._value("power_draw", " W"));
    const started = Date.parse(this._state("started")?.state);
    if (started && online) {
      const hours = Math.floor((Date.now() - started) / 3600000);
      line.push(`Up ${hours >= 24 ? `${Math.floor(hours / 24)}d ` : ""}${hours % 24}h`);
    }
    set(ui.line, line.join(" · "));

    const mode = this._state("mode")?.state;
    for (const option of ["normal", "claude", "always"]) press("mode_" + option, mode === option);
    ui.mode_claude.hidden = !info.claude && mode !== "claude";
    ui.modes.style.gridTemplateColumns = `repeat(${ui.mode_claude.hidden ? 2 : 3}, minmax(0, 1fr))`;
    ui.after.hidden = !info.claude;
    press("after", is("sleep_after_claude"));
    set(ui.afterSub, is("sleep_after_claude") ? "On, one time" : "Once, after all sessions end");
    const text = [this._value("status") + (info.awake_until ? ` until ${this._time(info.awake_until)}` : "")];
    if (info.claude) text.push(info.claude_working ? "Claude is working" : "Claude is idle");
    if (info.other_apps?.length) text.push(`Kept awake by ${info.other_apps.slice(0, 2).join(", ")}`);
    set(ui.sleepText, online ? text.join(" · ") : "Changes apply when the Mac is back");
    const limit = (key) => { const v = Number(this._state(key)?.state); return `Limit: ${v ? `${v} h` : "none"}`; };
    ui.awakeLimit.hidden = mode !== "always";
    set(ui.awakeLimit.querySelector("span"), limit("awake_limit"));

    const timer = online && info.sleep_at;
    set(ui.timerText, timer ? `Sleeps at ${this._time(info.sleep_at)}` : "Off");
    ui.cancel.hidden = !timer;

    set(ui.screenText, is("screen_on") ? `Stays on and unlocked${info.screen_until ? ` until ${this._time(info.screen_until)}` : ""}` : "Turns off and locks as usual");
    set(ui.screenLimit.querySelector("span"), limit("screen_limit"));
    press("keep", is("screen_on"));
    set(ui.keepSub, is("screen_on") ? "On" : "Off");
    const shown = this._state("brightness");
    const light = shown && !["unknown", "unavailable"].includes(shown.state) ? Number(shown.state) : null;
    press("dark", light === 0);
    set(ui.darkName, light === 0 ? "Light up" : "Go dark");
    set(ui.darkSub, light === 0 ? "Screen is dark" : "Saves battery");
    ui.dark.disabled = light === null;
    ui.bright.hidden = light === null;
    if (light !== null && !this._dragging) { ui.slider.value = light; set(ui.brightText, `${light}%`); }

    set(ui.macText, online ? "Works within about 10 seconds" : "Not reachable now");
    for (const key of ["lock", "sound", "sleep", ...TIMERS.map(([m]) => "timer" + m)]) ui[key].disabled = !online;
    for (const key of ["restart", "shutdown"]) { ui[key].hidden = !info.allow_power; ui[key].disabled = !online; }
    ui.actions.style.gridTemplateColumns = `repeat(${info.allow_power ? 5 : 3}, minmax(0, 1fr))`;
  }
}

if (!customElements.get("mac-sleep-card")) {
  customElements.define("mac-sleep-card", MacSleepCard);
  window.customCards = window.customCards || [];
  window.customCards.push({ type: "mac-sleep-card", name: "Mac Sleep Card", description: "Keep a Mac awake or put it to sleep.", preview: true });
}
