import { actionLabels, text, timestamp } from "./model.mjs";

const series = {
  state: ["Estado"],
  actuation_last_result: ["Resultado"],
  actuation_last_error: ["Error", { "": "Sin error" }],
  pending_action: ["Acción pendiente", { ...actionLabels, ninguna: "Sin acción", "": "Sin acción" }],
  pending_state: ["Estado de la acción", { "": "Sin acción" }],
  rule_enabled: ["Horario diario", { on: "Activado", off: "Desactivado" }],
  rule_time: ["Hora del horario"],
  rule_action: ["Acción del horario", actionLabels],
  blocker_count: ["Protecciones"],
};

export async function loadHistory(hass, station, stateLabels, now = Date.now()) {
  const entities = new Map(Object.entries(series)
    .filter(([key]) => station?.entities?.[key])
    .map(([key, labels]) => [station.entities[key], labels]));
  if (!entities.size) return [];
  const start = now - 86400000;
  const query = new URLSearchParams({
    filter_entity_id: [...entities.keys()].join(","),
    end_time: new Date(now).toISOString(),
    minimal_response: "1",
    no_attributes: "1",
  });
  const rows = await hass.callApi("GET", `history/period/${new Date(start).toISOString()}?${query}`);
  if (!Array.isArray(rows)) throw new TypeError("Respuesta de historial inválida");

  const events = [];
  for (const states of rows) {
    const metadata = Array.isArray(states) && entities.get(states[0]?.entity_id);
    if (!metadata) continue;
    const [label, labels = stateLabels] = metadata;
    let previous;
    for (const state of states) {
      const at = timestamp(state?.last_changed ?? state?.last_updated);
      const value = state?.state;
      if (at === null || at > now || typeof value !== "string" || previous === value) continue;
      previous = value;
      const display = Object.hasOwn(labels, value) ? labels[value] : text(value);
      if (at > start && display !== null) events.push({ at, label, value: display });
    }
  }
  return events.sort((left, right) => right.at - left.at).slice(0, 24);
}
