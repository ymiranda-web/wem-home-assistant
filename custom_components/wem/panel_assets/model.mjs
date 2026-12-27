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

export function versions(entity, legacy, installed) {
  const reported = text(entity?.state) && entity.attributes;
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
  if (!cleaned || cleaned.startsWith("0001-")) return null;
  const parsed = Date.parse(cleaned);
  return Number.isFinite(parsed) ? parsed : null;
}

export function countdown(end, now) {
  const seconds = Math.ceil((end - now) / 1000);
  if (seconds <= 0) return "Hora prevista alcanzada";
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const remainder = String(seconds % 60).padStart(2, "0");
  if (hours > 0) return `${hours} h ${String(minutes).padStart(2, "0")} min`;
  return `${minutes} min ${remainder} s`;
}

export function entityReader(hass, station) {
  const entity = (key) => hass?.states?.[station?.entities?.[key]];
  return { entity, state: (key) => text(entity(key)?.state) };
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
  if (hass?.connected !== true || !hass.user?.is_admin || !station
      || !Object.hasOwn(hass.services?.wem ?? {}, service)) return false;
  if (service === "wake_on_lan") return station.can_wake;
  if (read.state("online") !== "on") return false;
  if (service === "cancel_pending_suspend") return Boolean(read.state("pending_action"));
  if (service === "request_suspend") {
    const mode = read.state("actuation_mode") ?? "";
    return (mode === "suspend" || mode.startsWith("suspend_and_"))
      && !read.state("pending_action");
  }
  return true;
}
