import { UNKNOWN, blockers, canRun, countdown, entityReader, timestamp, versions } from "./model.mjs";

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
  actions: { suspend: "Suspender", suspend_force: "Suspensión forzada", poweroff: "Apagado" },
  profiles: { auto: "Automático", "power-saver": "Ahorro", balanced: "Equilibrado", performance: "Rendimiento" },
  versions: {
    agent: "Agente", package: "Paquete", gui: "GUI", desktop: "Escritorio / Tray",
    session: "Sesión", wemctl: "Herramienta wemctl", integration: "Componente HA",
  },
};

const actions = {
  request_suspend: {
    title: "Solicitar suspensión",
    detail: "WEM aplica su tiempo de aviso y comprueba las protecciones antes de suspender.",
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
  wake_on_lan: {
    title: "Encender estación",
    detail: "Home Assistant enviará la señal de encendido por red a esta estación.",
  },
  set_rule: {
    title: "Programar suspensión diaria",
    detail: "Se reemplazará la regla diaria de WEM con una suspensión normal, con 10 minutos de aviso, a la hora local de la estación.",
  },
  disable_rule: {
    service: "set_rule",
    title: "Desactivar horario diario",
    detail: "Se desactivará la regla diaria. El agente también puede cancelar una acción pendiente si empieza mientras se procesa el cambio.",
    data: { enabled: false },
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

const dateFormat = new Intl.DateTimeFormat("es", { dateStyle: "medium", timeStyle: "short" });
const numberFormat = new Intl.NumberFormat("es", { maximumFractionDigits: 1 });
const label = (dictionary, value) => Object.hasOwn(dictionary, value) ? dictionary[value] : value;
const date = (value) => value === null ? UNKNOWN : dateFormat.format(value);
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
    </header>
    <div class="grid">
      <section class="card controls">
        <h2>Acciones de la estación</h2>
        <p id="controls-help">WEM confirma las acciones publicando el nuevo estado.</p>
        <div class="buttons" id="controls" aria-describedby="controls-help"></div>
        <p id="feedback" role="status"></p>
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
        <h2>Energía y actividad</h2>
        <dl id="telemetry" class="metrics"></dl>
        <p id="telemetry-date" class="note"></p>
      </section>
      <section class="card">
        <h2>Horario y modo de control</h2>
        <p id="rule"></p>
        <div id="schedule" class="buttons"></div>
      </section>
      <section class="card">
        <h2>Última actividad de WEM</h2>
        <dl id="activity" class="facts"></dl>
      </section>
    </div>
    <dialog aria-labelledby="confirm-title" aria-describedby="confirm-detail">
      <form method="dialog">
        <h1 id="confirm-title"></h1>
        <p id="confirm-detail"></p>
        <div id="rule-field" hidden>
          <label for="rule-time">Hora local de la estación</label>
          <input id="rule-time" type="time" required disabled />
        </div>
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
  #nextAt = null;
  #registryUnsubscribe;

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
      this.feedback("");
      this.render();
    });
    const dialog = root.querySelector("dialog");
    dialog.querySelector("form").addEventListener("submit", (event) => {
      if (event.submitter?.value !== "confirm") return;
      event.preventDefault();
      dialog.close();
      void this.confirm();
    });

    for (const [key, action] of Object.entries(actions)) {
      const container = this.$(["set_rule", "disable_rule", "set_mode_observe_only"].includes(key)
        ? "schedule" : "controls");
      const button = appendText(container, "button", action.title);
      button.type = "button";
      button.dataset.action = key;
      button.setAttribute("aria-disabled", "true");
      if (key === "request_suspend") button.className = "primary";
      button.addEventListener("click", () => this.openConfirmation(key));
    }
  }

  $(id) {
    return this.shadowRoot.getElementById(id);
  }

  set hass(value) {
    const reconnected = value.connected && !this.#hass?.connected;
    this.#hass = value;
    if (reconnected && this.isConnected) void this.loadStations();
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
    this.#registryUnsubscribe?.();
    this.#registryUnsubscribe = undefined;
    this.#pending = null;
    this.shadowRoot.querySelector("dialog").close();
    clearInterval(this.#clock);
    this.#clock = undefined;
    cancelAnimationFrame(this.#frame);
    this.#frame = undefined;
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
    const mode = read.state("actuation_mode");
    this.write("mode", mode === "observe_only" ? "Solo observación" : mode ? "Actuación habilitada" : UNKNOWN);
    const pending = read.state("pending_action");
    const summary = read.entity("state")?.attributes;
    const pendingAt = timestamp(read.state("pending_execute_at"));
    const nextAt = pending ? pendingAt : timestamp(summary?.next_action_at);
    const pendingState = label(copy.states, read.state("pending_state"));
    const next = pending ? [label(copy.actions, pending), pendingState].filter(Boolean).join(" · ")
      : read.state("next_action");
    this.write("next", next ?? "Sin acción informada");
    this.updateClock(online ? nextAt : null);

    this.renderVersions(read);
    this.renderBlockers(read, online);
    this.renderDetails(read);

    this.write("controls-help", online ? "El agente comprueba cada solicitud. Revisa aquí el estado para confirmar el resultado."
      : "Los controles del agente requieren conexión. El encendido por red puede funcionar sin ella.");
    for (const button of this.shadowRoot.querySelectorAll("[data-action]")) {
      button.setAttribute("aria-disabled", String(!this.allowed(button.dataset.action, read)));
    }
  }

  updateClock(nextAt) {
    this.#nextAt = nextAt;
    this.tick();
    if (nextAt > Date.now() && this.#clock === undefined) {
      this.#clock = setInterval(() => this.tick(), 1000);
    }
  }

  tick() {
    const end = this.#nextAt;
    const now = Date.now();
    this.write("countdown", end === null ? "" : `${countdown(end, now)} · ${date(end)}`);
    if (end === null || end <= now) {
      clearInterval(this.#clock);
      this.#clock = undefined;
    }
  }

  renderVersions(read) {
    const info = versions(read.entity("versions"), read.state("agent_version"), this.#panel?.config?.version);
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
    this.write("version-date", updated === null ? "" : `Informe del agente: ${date(updated)}`);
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
      ["Perfil de energía", label(copy.profiles, read.state("power_profile"))],
    ]);
    const updated = timestamp(read.state("telemetry_updated_at"));
    this.write("telemetry-date", updated === null ? "No hay hora de medición."
      : `Medición: ${date(updated)}. La potencia es de la CPU, no del enchufe.`);
    const rule = read.state("rule_enabled");
    const action = read.state("rule_action");
    const time = read.state("rule_time");
    const rules = [
      rule === "on" ? `${label(copy.actions, action) ?? "Acción diaria"} · ${time ?? "Hora sin informar"} (hora de la estación).`
        : rule === "off" ? "No hay un horario diario activo." : "No se pudo leer el horario diario.",
      action === "suspend_force" && rule === "on" ? "La regla forzada puede actuar aunque haya bloqueos WEM." : "",
    ];
    this.write("rule", rules.filter(Boolean).join(" "));
    this.facts("activity", [
      ["Resultado", label(copy.states, read.state("actuation_last_result"))],
      ["Fecha", date(timestamp(read.state("actuation_last_action_at")))],
      ["Última decisión", label(copy.states, read.state("last_decision"))],
      ["Error informado", read.state("actuation_last_error")],
      ["Mantener encendida", read.entity("state")?.attributes?.keep_awake_active === true
        ? "Protección activa" : read.entity("state")?.attributes?.keep_awake_active === false
          ? "Sin protección temporal" : null],
    ]);
  }

  allowed(key, read = entityReader(this.#hass, this.#station)) {
    if (this.#busy || this.#loadState !== "ready") return false;
    if (["set_rule", "disable_rule"].includes(key) && read.state("pending_action")) return false;
    if (key === "disable_rule" && read.state("rule_enabled") !== "on") return false;
    if (key === "set_mode_observe_only" && read.state("actuation_mode") === "observe_only") return false;
    return canRun(actions[key].service ?? key, { hass: this.#hass, station: this.#station, read });
  }

  openConfirmation(key) {
    if (!this.allowed(key)) return;
    const dialog = this.shadowRoot.querySelector("dialog");
    if (dialog.open) return;
    const action = actions[key];
    const read = entityReader(this.#hass, this.#station);
    this.#pending = { key, station: this.#station.id, signature: this.pendingSignature(read) };
    this.write("confirm-title", action.title);
    this.write("confirm-detail", `${this.#station.name}: ${action.detail}`);
    const time = this.$("rule-time");
    this.$("rule-field").hidden = key !== "set_rule";
    time.disabled = key !== "set_rule";
    time.value = read.state("rule_time") ?? "";
    dialog.showModal();
  }

  pendingSignature(read) {
    return read.entity("state")?.attributes?.pending?.id
      ?? `${read.state("pending_action")}:${read.state("pending_execute_at")}`;
  }

  async confirm() {
    const pending = this.#pending;
    this.#pending = null;
    if (!pending) return;
    const { key, station } = pending;
    const read = entityReader(this.#hass, this.#station);
    if (station !== this.#station?.id || !this.allowed(key, read)
      || (key === "cancel_pending_suspend" && pending.signature !== this.pendingSignature(read))) {
      this.feedback("La estación cambió o la acción ya no está disponible.", true);
      this.render();
      return;
    }
    const action = actions[key];
    const data = key === "set_rule"
      ? { enabled: true, time: this.$("rule-time").value, action: "suspend", warning_seconds: 600 }
      : action.data;
    this.#busy = true;
    this.feedback("");
    this.render();
    try {
      await this.#hass.callService("wem", action.service ?? key, { ...data, config_entry_id: station });
      this.feedback(key === "wake_on_lan" ? "Señal enviada. Espera a que la estación aparezca en línea."
        : "Solicitud enviada. Comprueba el estado publicado por WEM para confirmar el resultado.");
    } catch {
      this.feedback("Home Assistant no pudo confirmar el envío. Revisa el estado antes de reintentar.", true);
    } finally {
      this.#busy = false;
      this.render();
    }
  }

  feedback(message, error = false) {
    this.$("feedback").classList.toggle("error", error);
    this.write("feedback", message);
  }
}

if (!customElements.get("wem-station-panel")) {
  customElements.define("wem-station-panel", WemStationPanel);
}
