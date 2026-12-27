export const UNKNOWN = "Sin datos";

const unavailable = new Set(["", "unknown", "unavailable", "none", "ninguna", "null"]);
const unknownVersions = new Set(["desconocida", "not_installed", "not-installed", "missing"]);
const versionFields = ["agent", "package", "gui", "desktop", "session", "wemctl", "integration"];

export function text(value) {
  if (typeof value !== "string" && typeof value !== "number") return null;
  const cleaned = String(value).trim();
  return unavailable.has(cleaned.toLowerCase()) ? null : cleaned;
}

function versionText(value) {
  const cleaned = text(value);
  return cleaned && !unknownVersions.has(cleaned.toLowerCase()) ? cleaned : null;
}

function flagged(value) {
  return value === true || value === 1 || value === "true" || value === "on"
    || (Array.isArray(value) && value.length > 0);
}

export function versions(entity, legacy, installed, summary) {
  const reported = (text(entity?.state) && entity.attributes) || summary;
  const values = {
    agent: versionText(reported?.agent) ?? versionText(entity?.state) ?? versionText(legacy),
    package: versionText(reported?.package),
    gui: versionText(reported?.gui),
    desktop: versionText(reported?.desktop),
    session: versionText(reported?.session),
    wemctl: versionText(reported?.wemctl),
    integration: versionText(installed),
  };
  return {
    values,
    incomplete: versionFields.some((key) => !values[key]),
    mismatch: flagged(reported?.mismatch),
    outdated: flagged(reported?.outdated),
    outdatedParts: Array.isArray(reported?.outdated) ? reported.outdated.map(text).filter(Boolean) : [],
    updated: reported?.updated_at,
  };
}

export function timestamp(value) {
  const cleaned = text(value);
  if (!cleaned || cleaned.startsWith("0001-") || !/(?:Z|[+-]\d{2}:\d{2})$/i.test(cleaned)) return null;
  const parsed = Date.parse(cleaned);
  return Number.isFinite(parsed) ? parsed : null;
}

export function countdown(end, now) {
  const seconds = Math.ceil((end - now) / 1000);
  if (seconds <= 0) return "Hora prevista alcanzada";
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const remainder = String(seconds % 60).padStart(2, "0");
  if (hours > 0) return `${hours} h ${String(minutes).padStart(2, "0")} min ${remainder} s`;
  return `${minutes} min ${remainder} s`;
}

export function entityReader(hass, station) {
  const entity = (key) => hass?.states?.[station?.entities?.[key]];
  return {
    entity, state: (key) => text(entity(key)?.state),
    summary: text(entity("state")?.state) ? entity("state").attributes ?? {} : {},
  };
}

export const profileLabels = {
  auto: "Automático", "power-saver": "Ahorro", balanced: "Equilibrado", performance: "Rendimiento",
};
export const actionLabels = { suspend: "Suspender", suspend_force: "Suspensión forzada", poweroff: "Apagar" };

export function profiles(read) {
  const current = read.state("power_profile");
  return {
    requested: text(read.summary.profile_requested) ?? text(read.summary.profile?.requested),
    effective: text(read.summary.profile_effective) ?? text(read.summary.profile?.effective) ?? current,
  };
}

export function capabilities(read) {
  const actuation = read.summary.actuation;
  const mode = (read.state("actuation_mode") ?? text(read.summary.actuation_mode) ?? "").split("_and_");
  return {
    suspend: actuation?.allow_suspend ?? mode.includes("suspend"),
    suspend_force: actuation?.allow_scheduled_force_suspend ?? mode.includes("scheduled_force_suspend"),
    poweroff: actuation?.allow_poweroff ?? mode.includes("poweroff"),
  };
}

export function pendingAction(read) {
  const detail = read.summary.pending;
  const action = text(detail?.action) ?? read.state("pending_action");
  return action ? {
    action, state: text(detail?.state) ?? read.state("pending_state"),
    at: timestamp(detail?.execute_at) ?? timestamp(read.state("pending_execute_at")),
    id: text(detail?.id),
  } : null;
}

const reasons = {
  blocked: "Hay una protección activa.",
  action_in_progress: "Ya hay una acción en ejecución.",
  actuation_disabled: "La actuación está desactivada en la estación.",
  observe_only: "La estación está en modo solo observación.",
  suspend_not_allowed: "La estación no permite suspender.",
  profile_rejected: "El sistema no pudo aplicar el perfil.",
  invalid_rule: "El agente no acepta la regla indicada.",
  invalid_params: "El agente no acepta los datos de la solicitud.",
};
const confirmReply = new Set(["request_suspend", "set_profile", "set_rule"]);

export async function runAction(hass, station, service, data) {
  if (service === "poweroff") {
    await hass.callService("button", "press", {}, { entity_id: station.entities.request_poweroff }, false);
    return { message: "Solicitud de apagado enviada. Comprueba la acción pendiente." };
  }
  const needsReply = confirmReply.has(service);
  const result = await hass.callService("wem", service, { ...data, config_entry_id: station.id },
    undefined, false, needsReply);
  if (service === "wake_on_lan") return { message: "Señal de encendido enviada." };
  if (!needsReply) return { message: "Solicitud enviada. Comprueba el estado de la estación." };
  const reply = result?.response;
  if (reply?.result === "unavailable") {
    return { error: true, message: "El canal de respuesta del agente no está disponible. No se envió la solicitud." };
  }
  if (!reply || reply.result === "timeout") {
    return { error: true, message: "El agente no confirmó la solicitud. Comprueba el estado antes de reintentar." };
  }
  if (reply.result === "failed" || reply.result === "rejected") {
    const detail = text(reply.details?.reason) ?? text(reply.details?.error)
      ?? (Object.hasOwn(reasons, reply.reason_code) ? reasons[reply.reason_code] : text(reply.reason_code));
    return { error: true, message: `El agente no aplicó la solicitud.${detail ? ` ${detail}` : ""}` };
  }
  if (reply.result !== "completed" && !(service === "request_suspend" && reply.result === "accepted")) {
    return { error: true, message: "El agente aún no confirma el resultado. Comprueba el estado antes de reintentar." };
  }
  if (service === "request_suspend") return { message: "El agente aceptó la suspensión. Revisa la cuenta atrás." };
  return { message: service === "set_profile" ? "El agente confirmó el cambio de perfil."
    : "El agente confirmó el cambio del horario." };
}

const blockerTypes = {
  opencode: ["OpenCode", "Trabajo o aprobación"],
  ssh: ["Conexión remota", "Sesión activa"],
  session: ["Sesión local", "Uso de la estación"],
  systemd: ["Protección del sistema", "Bloqueo del sistema"],
  inhibitor: ["Protección del sistema", "Bloqueo del sistema"],
  lease: ["Mantener encendida", "Protección temporal"],
  system: ["Sistema", "Periodo de protección"],
  observer: ["Comprobación incompleta", "Requiere atención"],
  actuation: ["Permisos de actuación", "Requiere atención"],
};

export function blockers(read) {
  const rawCount = read.state("blocker_count");
  const count = rawCount === null ? null : Number(rawCount);
  const summary = read.entity("state");
  const details = read.entity("blocker_count");
  const list = (text(details?.state) && details.attributes?.blockers)
    || (text(summary?.state) && summary.attributes?.blockers);
  const rows = Array.isArray(list) ? list.filter((item) => item && text(item.reason)).map((item) => {
    const [title, category] = Object.hasOwn(blockerTypes, item.type)
      ? blockerTypes[item.type] : ["Protección activa", "Bloqueo"];
    const attention = ["observer", "actuation"].includes(item.type)
      || /unhealthy|unknown|stale/.test(item.id ?? "");
    return { title, category, reason: text(item.reason), attention };
  }) : [];
  return { count: Number.isInteger(count) && count >= 0 ? count : null, rows };
}

export function canRun(service, { hass, station, read }) {
  if (hass?.connected !== true || !hass.user?.is_admin || !station) return false;
  if (service === "poweroff") {
    return read.state("online") === "on" && capabilities(read).poweroff === true
      && (read.state("actuation_mode") ?? read.summary.actuation_mode) !== "observe_only"
      && !pendingAction(read) && Boolean(read.entity("request_poweroff"))
      && read.entity("request_poweroff").state !== "unavailable"
      && Object.hasOwn(hass.services?.button ?? {}, "press");
  }
  if (!Object.hasOwn(hass.services?.wem ?? {}, service)) return false;
  if (service === "wake_on_lan") return station.can_wake;
  if (read.state("online") !== "on") return false;
  if (service === "cancel_pending_suspend") return Boolean(pendingAction(read));
  if (service === "request_suspend") {
    const mode = read.state("actuation_mode") ?? text(read.summary.actuation_mode);
    return mode !== "observe_only" && capabilities(read).suspend === true && !pendingAction(read);
  }
  return true;
}
