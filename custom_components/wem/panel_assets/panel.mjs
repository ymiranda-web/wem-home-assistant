import {
  UNKNOWN, actionLabels, blockers, canRun, capabilities, countdown, entityReader,
  pendingAction, profileLabels, profiles, runAction, timestamp, versions,
} from "./model.mjs";
import { dailyRule, nextPower, rulePayload, warningSeconds } from "./schedule.mjs";
import { loadHistory } from "./history.mjs";

const copy = {
  states: {
    blocked: "En uso o protegida", idle: "En reposo", active: "En uso",
    eligible: "Lista para suspender", ready: "Lista para suspender",
    warning: "Aviso de suspensión", countdown: "Cuenta atrás en curso",
    acting: "Ejecutando", suspended: "Suspendida", observing: "Supervisando",
    scheduled: "Programada", waiting_idle: "En espera de inactividad",
    executing: "En ejecución", cancelled: "Cancelada", completed: "Completada",
    failed: "Fallida", resumed: "Reanudada",
    would_suspend: "Simulación de suspensión", would_poweroff: "Simulación de apagado",
    suspend_requested: "Suspensión solicitada", poweroff_requested: "Apagado solicitado",
    preparing_sleep: "Preparando la suspensión",
  },
  versions: {
    agent: "Agente", package: "Paquete", gui: "GUI", desktop: "Escritorio / Tray",
    session: "Sesión", wemctl: "Herramienta wemctl", integration: "Componente HA",
  },
};

const actions = {
  wake_on_lan: {
    title: "Encender",
    detail: "Home Assistant enviará la señal de encendido por red a esta estación.",
  },
  request_suspend: {
    title: "Suspender ahora",
    detail: "WEM aplica su tiempo de aviso y comprueba las protecciones antes de suspender.",
  },
  poweroff: {
    title: "Apagar",
    detail: "El apagado cerrará la sesión. WEM comprueba las protecciones antes de apagar.",
  },
  cancel_pending_suspend: {
    title: "Cancelar acción pendiente",
    detail: "Se cancelará la acción pendiente actual. El horario diario seguirá vigente.",
  },
  keep_awake: {
    title: "Mantener encendida 1 h",
    detail: "Solicita una hora de protección frente a la suspensión normal. Una regla forzada puede ignorarla.",
    data: { duration_minutes: 60 },
  },
  set_rule: {
    title: "Guardar horario",
  },
  disable_rule: {
    service: "set_rule",
    title: "Desactivar horario diario",
    detail: "Se desactivará la regla diaria. El agente también puede cancelar una acción pendiente si empieza mientras se procesa el cambio.",
  },
  set_mode_observe_only: {
    title: "Pasar a solo observar",
    detail: "WEM dejará de actuar y solo observará. Para volver a activar el control tendrás que hacerlo en la estación.",
  },
};

const telemetry = {
  telemetry_cpu_load_percent: ["CPU", "%"],
  telemetry_memory_used_percent: ["Memoria usada", "%"],
  telemetry_temperature_cpu_c: ["Temperatura CPU", "°C"],
  telemetry_disk_root_free_gb: ["Espacio libre", "GB"],
  telemetry_rapl_cpu_watts: ["Potencia estimada CPU", "W"],
  opencode_active_sessions: ["Sesiones OpenCode", ""],
  ssh_sessions: ["Conexiones remotas", ""],
};

const dates = new Map();
const numberFormat = new Intl.NumberFormat("es", { maximumFractionDigits: 1 });
const label = (dictionary, value) => Object.hasOwn(dictionary, value) ? dictionary[value] : value;
function date(value, zone) {
  if (value === null) return UNKNOWN;
  if (!dates.has(zone)) {
    const options = { dateStyle: "medium", timeStyle: "short" };
    try {
      dates.set(zone, new Intl.DateTimeFormat("es", { ...options, timeZone: zone }));
    } catch (error) {
      if (!(error instanceof RangeError)) throw error;
      dates.set(zone, new Intl.DateTimeFormat("es", options));
    }
  }
  return dates.get(zone).format(value);
}
const appendText = (parent, tag, value) => {
  const element = document.createElement(tag);
  element.textContent = value;
  parent.append(element);
  return element;
};

const template = document.createElement("template");
template.innerHTML = `
  <header class="bar"><ha-menu-button></ha-menu-button><span>WEM</span></header>
  <main lang="es">
    <header class="hero">
      <div class="hero-top">
        <div>
          <p class="eyebrow">WORKSTATION ENERGY MANAGER</p>
          <h1 id="station-name">Estación de trabajo</h1>
        </div>
        <div id="station-picker" hidden>
          <label for="station">Estación</label>
          <select id="station"></select>
        </div>
      </div>
      <p class="banner" id="message" hidden></p>
      <div class="signals">
        <div><span>Estado actual</span><strong id="status"></strong></div>
        <div><span>Modo de control</span><strong id="mode"></strong></div>
        <div><span>Próxima acción</span><strong id="next"></strong><small id="countdown"></small></div>
      </div>
      <div class="buttons primary-actions" id="primary-actions" aria-describedby="primary-help"></div>
      <p id="primary-help" class="note"></p>
      <p id="feedback" role="status"></p>
    </header>
    <div class="grid">
      <section class="card controls">
        <h2>Acciones de la estación</h2>
        <div class="buttons" id="controls"></div>
      </section>
      <section class="card versions">
        <h2>Versiones instaladas</h2>
        <p id="version-warning" class="banner" hidden></p>
        <dl id="versions" class="facts"></dl>
        <p id="version-date" class="note"></p>
      </section>
      <section class="card protections">
        <h2>Qué impide suspender</h2>
        <p id="blocker-summary"></p>
        <ul class="blockers" id="blockers"></ul>
        <p id="blocker-note" class="note"></p>
      </section>
      <section class="card">
        <h2>Energía y perfil</h2>
        <dl id="profiles" class="facts"></dl>
        <form id="profile-form" class="fields-inline">
          <div><label for="profile">Cambiar perfil</label><select id="profile" required></select></div>
          <button type="submit">Aplicar perfil</button>
        </form>
        <p id="profile-feedback" role="status"></p>
        <dl id="telemetry" class="metrics"></dl>
        <p id="telemetry-date" class="note"></p>
      </section>
      <section class="card">
        <h2>Planificador diario</h2>
        <p id="rule"></p>
        <p id="schedule-countdown" class="note"></p>
        <div class="fields-inline">
          <div><label for="rule-action">Acción diaria</label><select id="rule-action" aria-describedby="rule-help"></select></div>
          <div><label for="rule-time">Hora de la estación</label><input id="rule-time" type="time" aria-describedby="rule-help"></div>
        </div>
        <p id="rule-help" class="note"></p>
        <div id="schedule" class="buttons"></div>
        <p id="schedule-feedback" role="status"></p>
      </section>
      <section class="card">
        <h2>Última actuación de WEM</h2>
        <dl id="activity" class="facts"></dl>
      </section>
      <section class="card history">
        <div class="section-heading">
          <div><h2>Historial reciente</h2><p class="note">Últimas 24 horas · hasta 24 cambios</p></div>
          <button id="refresh-history" type="button">Actualizar historial</button>
        </div>
        <p id="history-status" role="status"></p>
        <ol id="history" class="history-list"></ol>
      </section>
    </div>
    <dialog aria-labelledby="confirm-title" aria-describedby="confirm-detail">
      <form method="dialog">
        <h1 id="confirm-title"></h1>
        <p id="confirm-detail"></p>
        <div class="buttons dialog-buttons">
          <button value="cancel" formnovalidate autofocus>Volver</button>
          <button value="confirm" class="primary">Confirmar</button>
        </div>
      </form>
    </dialog>
  </main>`;

class WemStationPanel extends HTMLElement {
  #hass;
  #panel;
  #station;
  #stations = [];
  #pending;
  #busy = false;
  #loadState = "loading";
  #loadRequest = 0;
  #clock;
  #frame;
  #next;
  #registryUnsubscribe;
  #scheduleDirty = false;
  #profileDirty = false;
  #historyRequest = 0;
  #historyKey;

  constructor() {
    super();
    const root = this.attachShadow({ mode: "open" });
    const style = document.createElement("link");
    style.rel = "stylesheet";
    const url = new URL("./panel.css", import.meta.url);
    url.search = new URL(import.meta.url).search;
    style.href = url.href;
    root.append(style, template.content.cloneNode(true));

    this.$("station").addEventListener("change", (event) => {
      this.#station = this.#stations.find((station) => station.id === event.target.value);
      this.resetStation();
      this.render();
      void this.refreshHistory();
    });
    for (const [key, title] of Object.entries(profileLabels)) {
      appendText(this.$("profile"), "option", title).value = key;
    }
    for (const [key, title] of Object.entries(actionLabels)) {
      appendText(this.$("rule-action"), "option", title).value = key;
    }
    this.$("profile").addEventListener("change", () => { this.#profileDirty = true; });
    this.$("profile-form").addEventListener("submit", (event) => {
      event.preventDefault();
      void this.applyProfile();
    });
    for (const input of [this.$("rule-action"), this.$("rule-time")]) {
      input.addEventListener("input", () => { this.#scheduleDirty = true; this.render(); });
    }
    this.$("refresh-history").addEventListener("click", () => void this.refreshHistory());
    const dialog = root.querySelector("dialog");
    dialog.querySelector("form").addEventListener("submit", (event) => {
      if (event.submitter?.value !== "confirm") return;
      event.preventDefault();
      dialog.close();
      void this.confirm();
    });

    for (const [key, action] of Object.entries(actions)) {
      const main = ["request_suspend", "wake_on_lan"].includes(key);
      const container = this.$(main ? "primary-actions" : ["set_rule", "disable_rule"].includes(key)
        ? "schedule" : "controls");
      const button = appendText(container, "button", action.title);
      button.type = "button";
      button.dataset.action = key;
      button.setAttribute("aria-disabled", "true");
      if (main || key === "set_rule") button.className = "primary";
      button.addEventListener("click", () => this.openConfirmation(key));
    }
  }

  $(id) {
    return this.shadowRoot.getElementById(id);
  }

  set hass(value) {
    const reconnected = value.connected && !this.#hass?.connected;
    this.#hass = value;
    if (reconnected && this.isConnected) {
      this.#historyKey = undefined;
      void this.loadStations();
    }
    this.queueRender();
  }

  set panel(value) {
    this.#panel = value;
    this.queueRender();
  }

  connectedCallback() {
    if (this.#hass?.connected) void this.loadStations();
    this.render();
  }

  disconnectedCallback() {
    ++this.#loadRequest;
    ++this.#historyRequest;
    this.#historyKey = undefined;
    this.#registryUnsubscribe?.();
    this.#registryUnsubscribe = undefined;
    this.#pending = null;
    this.shadowRoot.querySelector("dialog").close();
    clearInterval(this.#clock);
    this.#clock = undefined;
    cancelAnimationFrame(this.#frame);
    this.#frame = undefined;
  }

  resetStation() {
    this.#scheduleDirty = false;
    this.#profileDirty = false;
    for (const id of ["feedback", "profile-feedback", "schedule-feedback"]) this.feedback("", false, id);
  }

  queueRender() {
    if (!this.isConnected || this.#frame !== undefined) return;
    this.#frame = requestAnimationFrame(() => {
      this.#frame = undefined;
      this.render();
    });
  }

  async loadStations() {
    const request = ++this.#loadRequest;
    try {
      const result = await this.#hass.callWS({ type: "wem/panel_info" });
      if (request !== this.#loadRequest) return;
      this.#loadState = "ready";
      this.#stations = result.stations;
      const previous = this.#station?.id;
      this.#station = this.#stations.find((station) => station.id === previous) ?? this.#stations[0];
      if (previous !== this.#station?.id) this.resetStation();
      const select = this.$("station");
      select.replaceChildren();
      for (const station of this.#stations) {
        const option = appendText(select, "option", station.name);
        option.value = station.id;
      }
      if (this.#station) select.value = this.#station.id;
      this.$("station-picker").hidden = this.#stations.length < 2;
      if (!this.#registryUnsubscribe) this.watchRegistry(this.#hass.connection);
    } catch {
      if (request !== this.#loadRequest) return;
      this.#loadState = "error";
      this.#station = undefined;
      this.$("station-picker").hidden = true;
    }
    this.render();
    const key = JSON.stringify(this.#station);
    if (key !== this.#historyKey) {
      this.#historyKey = key;
      void this.refreshHistory();
    }
  }

  watchRegistry(connection) {
    const subscription = connection.subscribeEvents(() => this.loadStations(), "entity_registry_updated");
    this.#registryUnsubscribe = () => {
      void subscription.then((unsubscribe) => unsubscribe()).catch(() => {});
    };
  }

  write(id, value) {
    const element = this.$(id);
    if (element.textContent !== value) element.textContent = value;
  }

  facts(id, entries) {
    const list = this.$(id);
    const fragment = document.createDocumentFragment();
    for (const [title, value] of entries) {
      const item = document.createElement("div");
      appendText(item, "dt", title);
      appendText(item, "dd", value ?? UNKNOWN);
      fragment.append(item);
    }
    const comparison = list.cloneNode(false);
    comparison.append(fragment.cloneNode(true));
    if (!list.isEqualNode(comparison)) list.replaceChildren(fragment);
  }

  availability(read) {
    if (!this.#hass) return "Conectando con Home Assistant…";
    if (!this.#hass.connected) return "Home Assistant está sin conexión. Los datos pueden estar desactualizados.";
    if (this.#loadState === "loading") return "Buscando estaciones configuradas…";
    if (this.#loadState === "error") return "No se pudo cargar la estación. Vuelve a abrir el panel para reintentar.";
    if (!this.#station) return "Añade Workstation Energy Manager en Ajustes → Dispositivos y servicios.";
    if (read.state("online") === "off") return "Agente desconectado. Los datos disponibles pueden ser los últimos recibidos.";
    if (read.state("online") !== "on") return "Sin señal del agente. Comprueba que esté conectado y publique sus entidades.";
    return "";
  }

  render() {
    const read = entityReader(this.#hass, this.#station);
    const online = this.#hass?.connected && read.state("online") === "on";
    const reason = this.availability(read);
    this.write("station-name", this.#station?.name ?? "Estación de trabajo");
    this.write("message", reason);
    this.$("message").hidden = !reason;
    const current = label(copy.states, read.state("state"));
    this.write("status", online ? current ?? "En línea" : "Sin conexión confirmada");
    const mode = read.state("actuation_mode") ?? read.summary.actuation_mode;
    this.write("mode", mode === "observe_only" ? "Solo observación" : mode ? "Actuación habilitada" : UNKNOWN);
    const next = nextPower(read, this.#hass?.config?.time_zone, Date.now());
    const nextLabel = next.action
      ? [label(actionLabels, next.action), label(copy.states, next.state),
        next.kind === "daily" ? "Horario diario" : null].filter(Boolean).join(" · ")
      : next.description;
    this.write("next", nextLabel ?? "Sin acción informada");
    this.updateClock(online ? next : null);

    this.renderVersions(read);
    this.renderBlockers(read, online);
    this.renderDetails(read);

    this.renderSchedule(read);
    const help = [];
    if (!this.#station?.can_wake) help.push("Configura la dirección MAC para encender por red.");
    if (!online) help.push("La suspensión requiere que el agente esté conectado.");
    else if (mode === "observe_only") help.push("La estación está en modo solo observación.");
    else if (pendingAction(read)) help.push("Ya hay una acción pendiente.");
    else if (capabilities(read).suspend !== true) help.push("El agente no permite suspender ahora.");
    this.write("primary-help", help.join(" "));
    this.shadowRoot.querySelector('[data-action="poweroff"]').hidden =
      capabilities(read).poweroff !== true || !read.entity("request_poweroff");
    for (const button of this.shadowRoot.querySelectorAll("[data-action]")) {
      button.setAttribute("aria-disabled", String(!this.allowed(button.dataset.action, read)));
    }
  }

  updateClock(next) {
    this.#next = next;
    this.tick();
    if (next?.at > Date.now() && this.#clock === undefined && this.isConnected) {
      this.#clock = setInterval(() => this.tick(), 1000);
    }
  }

  tick() {
    const next = this.#next;
    const end = next?.at ?? null;
    const now = Date.now();
    const formatted = end !== null ? `${date(end, next.zone)} · ${countdown(end, now)}`
      : next?.kind === "daily" ? "No se pudo estimar la hora exacta en la zona de la estación."
      : next?.kind === "pending" ? "El agente aún no informa una hora." : "";
    this.write("countdown", formatted);
    this.write("schedule-countdown", formatted ? `Próxima acción: ${formatted}` : "");
    if (end === null || end <= now) {
      clearInterval(this.#clock);
      this.#clock = undefined;
      if (end !== null && next.kind !== "pending") this.queueRender();
    }
  }

  renderVersions(read) {
    const info = versions(read.entity("versions"), read.state("agent_version"),
      this.#panel?.config?.version, read.summary.versions);
    const warnings = [];
    if (info.mismatch) warnings.push("El agente detectó versiones que no coinciden.");
    if (info.outdated) {
      const outdated = info.outdatedParts.map((key) => label(copy.versions, key));
      warnings.push(outdated.length ? `Versiones desactualizadas: ${outdated.join(", ")}.`
        : "El agente informó de versiones desactualizadas.");
    }
    if (info.incomplete) warnings.push("Faltan versiones por informar.");
    this.write("version-warning", warnings.join(" "));
    this.$("version-warning").hidden = !warnings.length;
    this.facts("versions", Object.entries(copy.versions).map(([key, title]) => [
      title, info.values[key] ?? "No informada",
    ]));
    const updated = timestamp(info.updated);
    this.write("version-date", updated === null ? "" : `Informe del agente: ${date(updated, this.#hass?.config?.time_zone)}`);
  }

  renderBlockers(read, online) {
    const { count, rows } = blockers(read);
    const list = this.$("blockers");
    const fragment = document.createDocumentFragment();
    for (const row of rows) {
      const item = document.createElement("li");
      item.className = row.attention ? "attention" : "protected";
      appendText(item, "strong", row.title);
      appendText(item, "span", row.attention ? "Atención" : row.category).className = "severity";
      appendText(item, "p", row.reason);
      fragment.append(item);
    }
    const comparison = list.cloneNode(false);
    comparison.append(fragment.cloneNode(true));
    if (!list.isEqualNode(comparison)) list.replaceChildren(fragment);
    const canSuspend = read.state("can_suspend");
    const summary = count && count > 0 ? `${count} ${count === 1 ? "protección activa" : "protecciones activas"}`
      : canSuspend === "on" ? "WEM no detecta impedimentos para suspender."
        : "No se puede confirmar que la suspensión sea segura.";
    this.write("blocker-summary", online ? summary : `Sin datos en directo. ${count ? `Último informe: ${summary.toLowerCase()}.` : ""}`.trim());
    this.write("blocker-note", count > rows.length
      ? `El agente no detalló todos los bloqueos.${rows.length === 0 && read.state("last_block_reason")
        ? ` Último motivo: ${read.state("last_block_reason")}.` : ""}`
      : "");
  }

  renderDetails(read) {
    this.facts("telemetry", [
      ...Object.entries(telemetry).map(([key, [title, unit]]) => {
        const state = read.state(key);
        const number = state === null ? NaN : Number(state);
        return [title, Number.isFinite(number) ? `${numberFormat.format(number)} ${unit}`.trim() : null];
      }),
    ]);
    const current = profiles(read);
    this.facts("profiles", [
      ["Solicitado", label(profileLabels, current.requested)],
      ["Efectivo", label(profileLabels, current.effective)],
    ]);
    if (!this.#profileDirty) {
      const selected = current.requested ?? current.effective;
      this.$("profile").value = Object.hasOwn(profileLabels, selected) ? selected : "auto";
    }
    const allowProfile = this.allowed("set_profile", read);
    this.$("profile").disabled = !allowProfile;
    this.$("profile-form").querySelector("button").disabled = !allowProfile;
    const updated = timestamp(read.state("telemetry_updated_at"));
    const zone = this.#hass?.config?.time_zone;
    this.write("telemetry-date", updated === null ? "No hay hora de medición."
      : `Medición: ${date(updated, zone)}. La potencia es de la CPU, no del enchufe.`);
    this.facts("activity", [
      ["Resultado", label(copy.states, read.state("actuation_last_result"))],
      ["Fecha", date(timestamp(read.state("actuation_last_action_at")), zone)],
      ["Última decisión", label(copy.states, read.state("last_decision"))],
      ["Error informado", read.state("actuation_last_error")],
      ["Mantener encendida", read.entity("state")?.attributes?.keep_awake_active === true
        ? "Protección activa" : read.entity("state")?.attributes?.keep_awake_active === false
          ? "Sin protección temporal" : null],
    ]);
  }

  renderSchedule(read) {
    const rule = dailyRule(read);
    const action = this.$("rule-action");
    const available = capabilities(read);
    if (!this.#scheduleDirty) {
      const fallback = Object.keys(actionLabels).find((key) => available[key] === true) ?? "suspend";
      action.value = Object.hasOwn(actionLabels, rule.action) ? rule.action : fallback;
      this.$("rule-time").value = rule.time ?? "";
    }
    for (const option of action.options) {
      const allowed = available[option.value] === true;
      option.disabled = !allowed;
      option.textContent = `${actionLabels[option.value]}${allowed ? "" : " · No permitido por la estación"}`;
    }
    const editable = this.allowed("set_rule", read);
    action.disabled = !editable;
    this.$("rule-time").disabled = !editable;
    const warn = rule.warning === null ? "" : ` · Aviso actual: ${rule.warning / 60} min`;
    const current = rule.enabled === null ? "No se pudo leer el horario."
      : `${rule.enabled ? "Activo" : "Desactivado"}${rule.time ? ` · ${label(actionLabels, rule.action) ?? "Acción sin informar"} a las ${rule.time}${warn}` : ""}.`;
    this.write("rule", current);
    const timing = `Aviso al guardar: ${warningSeconds(action.value) / 60} min.`;
    this.write("rule-help", pendingAction(read) ? "Cancela la acción pendiente antes de cambiar el horario."
      : action.value === "suspend_force" ? `${timing} La suspensión forzada puede ignorar bloqueos de WEM.` : timing);
  }

  async refreshHistory() {
    const request = ++this.#historyRequest;
    const list = this.$("history");
    list.replaceChildren();
    if (!this.#hass?.connected || !this.#station) {
      this.write("history-status", "El historial requiere una estación conectada a Home Assistant.");
      return;
    }
    const zone = this.#hass.config?.time_zone;
    this.write("history-status", "Cargando historial…");
    try {
      const events = await loadHistory(this.#hass, this.#station, copy.states);
      if (request !== this.#historyRequest) return;
      this.write("history-status", events.length ? "" : "No hay cambios registrados en este periodo.");
      for (const event of events) {
        const item = document.createElement("li");
        const when = appendText(item, "time", date(event.at, zone));
        when.dateTime = new Date(event.at).toISOString();
        appendText(item, "span", `${event.label}: ${event.value}`);
        list.append(item);
      }
    } catch {
      if (request === this.#historyRequest) {
        this.write("history-status", "No se pudo consultar el historial de Home Assistant. Intenta actualizarlo.");
      }
    }
  }

  allowed(key, read = entityReader(this.#hass, this.#station)) {
    if (this.#busy || this.#loadState !== "ready") return false;
    if (["set_rule", "disable_rule"].includes(key) && pendingAction(read)) return false;
    if (key === "disable_rule" && !dailyRule(read).enabled) return false;
    if (key === "set_mode_observe_only"
        && (read.state("actuation_mode") ?? read.summary.actuation_mode) === "observe_only") return false;
    return canRun(actions[key]?.service ?? key, { hass: this.#hass, station: this.#station, read });
  }

  schedulePayload(key, read) {
    if (key === "set_rule") return rulePayload(read, {
      enabled: true, action: this.$("rule-action").value, time: this.$("rule-time").value,
    });
    const rule = dailyRule(read);
    return rulePayload(read, { enabled: false, action: rule.action, time: rule.time });
  }

  openConfirmation(key) {
    if (!this.allowed(key)) return;
    const dialog = this.shadowRoot.querySelector("dialog");
    if (dialog.open) return;
    const action = actions[key];
    const read = entityReader(this.#hass, this.#station);
    const schedule = ["set_rule", "disable_rule"].includes(key);
    const data = schedule ? this.schedulePayload(key, read) : action.data;
    if (schedule && !data) {
      this.feedback("Elige una acción permitida y una hora válida.", true, "schedule-feedback");
      return;
    }
    this.#pending = {
      key, data, station: this.#station.id,
      signature: schedule ? JSON.stringify(dailyRule(read)) : this.pendingSignature(read),
    };
    this.write("confirm-title", action.title);
    const detail = key === "set_rule"
      ? `${actionLabels[data.action]} todos los días a las ${data.time}, con ${data.warning_seconds / 60} min de aviso.${data.action === "suspend_force"
        ? " La suspensión forzada puede actuar aunque haya bloqueos de WEM." : ""}`
      : action.detail;
    this.write("confirm-detail", `${this.#station.name}: ${detail}`);
    dialog.showModal();
  }

  pendingSignature(read) {
    const pending = pendingAction(read);
    return pending?.id ?? `${pending?.action}:${pending?.at}`;
  }

  async confirm() {
    const pending = this.#pending;
    this.#pending = null;
    if (!pending) return;
    const { key, station, data } = pending;
    const read = entityReader(this.#hass, this.#station);
    const schedule = ["set_rule", "disable_rule"].includes(key);
    const feedbackId = schedule ? "schedule-feedback" : "feedback";
    if (station !== this.#station?.id || !this.allowed(key, read)
      || (schedule && (!rulePayload(read, data) || pending.signature !== JSON.stringify(dailyRule(read))))
      || (key === "cancel_pending_suspend" && pending.signature !== this.pendingSignature(read))) {
      this.feedback("La estación cambió o la acción ya no está disponible.", true, feedbackId);
      this.render();
      return;
    }
    const applied = await this.execute(actions[key].service ?? key, data, feedbackId);
    if (applied && schedule && station === this.#station?.id) this.#scheduleDirty = false;
  }

  async applyProfile() {
    const profile = this.$("profile").value;
    if (!this.allowed("set_profile") || !Object.hasOwn(profileLabels, profile)) return;
    const station = this.#station.id;
    const applied = await this.execute("set_profile", { profile }, "profile-feedback");
    if (applied && station === this.#station?.id) this.#profileDirty = false;
  }

  async execute(service, data, feedbackId) {
    const station = this.#station;
    this.#busy = true;
    this.feedback("Enviando solicitud…", false, feedbackId);
    this.render();
    try {
      const { message, error } = await runAction(this.#hass, station, service, data);
      if (station.id === this.#station?.id) this.feedback(message, error, feedbackId);
      return !error;
    } catch (error) {
      if (station.id === this.#station?.id) {
        const detail = typeof error?.message === "string" ? ` ${error.message}` : "";
        this.feedback(`Home Assistant no pudo completar la solicitud.${detail}`, true, feedbackId);
      }
      return false;
    } finally {
      this.#busy = false;
      if (this.isConnected) this.render();
    }
  }

  feedback(message, error = false, id = "feedback") {
    this.$(id).classList.toggle("error", Boolean(error));
    this.write(id, message);
  }
}

if (!customElements.get("wem-station-panel")) {
  customElements.define("wem-station-panel", WemStationPanel);
}
