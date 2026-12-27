import { actionLabels, capabilities, pendingAction, text, timestamp } from "./model.mjs";

const day = 86400000;
const hour = 3600000;
const validTime = /^(?:[01]\d|2[0-3]):[0-5]\d$/;

export function warningSeconds(action) {
  return action === "suspend_force" ? 1800 : 600;
}

export function dailyRule(read) {
  const rule = read.summary.rule;
  const time = text(rule?.time) ?? read.state("rule_time");
  const enabled = read.state("rule_enabled");
  return {
    time: validTime.test(time) ? time : null,
    enabled: rule?.enabled ?? (enabled === null ? null : enabled === "on"),
    action: text(rule?.action) ?? read.state("rule_action"),
    warning: Number.isInteger(rule?.warning_seconds) ? rule.warning_seconds : null,
    zone: text(rule?.time_zone) ?? text(read.summary.time_zone),
  };
}

export function rulePayload(read, { enabled, time, action }) {
  if (!validTime.test(time) || !Object.hasOwn(actionLabels, action)
      || (enabled && capabilities(read)[action] !== true)) return null;
  return { enabled, time, action, warning_seconds: warningSeconds(action), sync_legacy_helpers: true };
}

const formatters = new Map();

function wallMillis(epoch, zone) {
  if (!formatters.has(zone)) {
    formatters.set(zone, new Intl.DateTimeFormat("en-GB", {
      timeZone: zone, year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", second: "2-digit", hourCycle: "h23",
    }));
  }
  const parts = Object.fromEntries(formatters.get(zone).formatToParts(epoch)
    .filter(({ type }) => type !== "literal").map(({ type, value }) => [type, Number(value)]));
  return Date.UTC(parts.year, parts.month - 1, parts.day, parts.hour, parts.minute, parts.second);
}

export function nextDaily(time, zone, now) {
  if (!validTime.test(time) || !zone) return null;
  try {
    const localNow = wallMillis(now, zone);
    const [hours, minutes] = time.split(":").map(Number);
    const today = Math.floor(localNow / day) * day + (hours * 60 + minutes) * 60000;
    const target = today <= localNow ? today + day : today;
    // Check both sides of a clock transition. Do not guess an ambiguous time.
    const offsets = new Set([-36, 0, 36].map((step) => {
      const sample = target + step * hour;
      return wallMillis(sample, zone) - sample;
    }));
    const candidates = [...offsets].map((offset) => target - offset)
      .filter((epoch) => wallMillis(epoch, zone) === target);
    return candidates.length === 1 && candidates[0] > now ? candidates[0] : null;
  } catch (error) {
    if (error instanceof RangeError) return null;
    throw error;
  }
}

export function nextPower(read, haZone, now) {
  const pending = pendingAction(read);
  const rule = dailyRule(read);
  const zone = rule.zone ?? haZone;
  if (pending) return { ...pending, zone, kind: "pending" };
  const advertised = timestamp(read.summary.next_action_at);
  if (advertised !== null && advertised > now) {
    return { at: advertised, zone, kind: "reported", description: read.state("next_action") ?? text(read.summary.next_action) };
  }
  if (rule.enabled && rule.time) {
    return { at: nextDaily(rule.time, zone, now), zone, kind: "daily", action: rule.action };
  }
  return { at: null, zone, description: read.state("next_action") ?? text(read.summary.next_action) };
}
