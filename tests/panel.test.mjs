import assert from "node:assert/strict";
import test from "node:test";
import {
  blockers, canRun, countdown, entityReader, profiles, runAction, timestamp, versions,
} from "../custom_components/wem/panel_assets/model.mjs";
import { nextDaily, nextPower, rulePayload } from "../custom_components/wem/panel_assets/schedule.mjs";
import { loadHistory } from "../custom_components/wem/panel_assets/history.mjs";

test("versions support previous agents and accept the complete new report", () => {
  const previous = versions(undefined, "v0.2.11", "0.2.0");
  assert.equal(previous.values.agent, "v0.2.11");
  assert.equal(previous.values.gui, null);
  assert.equal(previous.incomplete, true);

  const next = versions({
    state: "v0.3.0", attributes: {
      package: "0.3.0", gui: "v0.2.11", desktop: "v0.3.0", session: "v0.3.0",
      wemctl: "v0.3.0", mismatch: true, outdated: ["gui"], updated_at: "2026-12-27T15:00:00Z",
    },
  }, "v0.2.11", "0.2.0");
  assert.equal(next.values.agent, "v0.3.0");
  assert.equal(next.values.integration, "0.2.0");
  assert.equal(next.incomplete, false);
  assert.equal(next.mismatch, true);
  assert.equal(next.outdated, true);
  assert.deepEqual(next.outdatedParts, ["gui"]);
  assert.equal(versions({ state: "unavailable", attributes: { mismatch: true } }).mismatch, false);
});

test("timestamps reject empty/sentinel values and countdown never goes negative", () => {
  const end = timestamp("2026-12-27T15:00:00.999999Z");
  assert.equal(timestamp("0001-01-01T00:00:00Z"), null);
  assert.equal(timestamp("nonsense"), null);
  assert.equal(countdown(end, end - 63000), "1 min 03 s");
  assert.equal(countdown(end, end), "Hora prevista alcanzada");
});

test("blockers preserve agent descriptions and give monitoring faults more prominence", () => {
  const station = { entities: { blocker_count: "sensor.renamed" } };
  const hass = { states: { "sensor.renamed": {
    state: "2", attributes: { blockers: [{ type: "observer", reason: "No se puede comprobar la sesión" }, null] },
  } } };
  assert.deepEqual(blockers(entityReader(hass, station)), {
    count: 2, rows: [{
      title: "Comprobación incompleta", category: "Requiere atención",
      reason: "No se puede comprobar la sesión", attention: true,
    }],
  });
  assert.deepEqual(blockers(entityReader(hass, {})), { count: null, rows: [] });
});

test("only mapped, online stations can be controlled; Wake-on-LAN is the offline exception", () => {
  const hass = {
    connected: true, user: { is_admin: true }, services: {
      wem: { request_suspend: {}, cancel_pending_suspend: {}, wake_on_lan: {} },
    },
    states: {
      "binary_sensor.second": { state: "off" }, "sensor.mode": { state: "observe_only" },
      "sensor.pending": { state: "ninguna" },
    },
  };
  const station = { can_wake: true, entities: {
    online: "binary_sensor.second", actuation_mode: "sensor.mode", pending_action: "sensor.pending",
  } };
  const enabled = (service) => canRun(service, { hass, station, read: entityReader(hass, station) });
  assert.equal(enabled("wake_on_lan"), true);
  assert.equal(enabled("request_suspend"), false);
  hass.states["binary_sensor.second"].state = "on";
  assert.equal(enabled("request_suspend"), false);
  hass.states["sensor.mode"].state = "suspend_and_scheduled_force_suspend";
  assert.equal(enabled("request_suspend"), true);
  hass.states["sensor.pending"].state = "suspend";
  assert.equal(enabled("request_suspend"), false);
  assert.equal(enabled("cancel_pending_suspend"), true);
  hass.user.is_admin = false;
  assert.equal(enabled("cancel_pending_suspend"), false);
});

test("confirmed actions target the selected station and use the agent's actual rejection", async () => {
  const calls = [];
  const hass = { callService: async (...args) => {
    calls.push(args);
    return { response: { result: "rejected", reason_code: "blocked", details: { reason: "Sesión local activa" } } };
  } };
  const station = { id: "segunda" };
  assert.deepEqual(await runAction(hass, station, "request_suspend"), {
    error: true, message: "El agente no aplicó la solicitud. Sesión local activa",
  });
  await runAction(hass, station, "wake_on_lan");
  await runAction(hass, station, "set_profile", { profile: "balanced" });
  assert.deepEqual(calls, [
    ["wem", "request_suspend", { config_entry_id: "segunda" }, undefined, false, true],
    ["wem", "wake_on_lan", { config_entry_id: "segunda" }, undefined, false, false],
    ["wem", "set_profile", { config_entry_id: "segunda", profile: "balanced" }, undefined, false, true],
  ]);
});

function stationState(summary, extra = {}) {
  const states = { state: { state: "idle", attributes: summary }, ...extra };
  return entityReader({ states }, { entities: Object.fromEntries(Object.keys(states).map((key) => [key, key])) });
}

test("requested and effective profiles are independent, with an older select fallback", () => {
  assert.deepEqual(profiles(stationState({ profile_requested: "auto", profile_effective: "performance" })), {
    requested: "auto", effective: "performance",
  });
  assert.deepEqual(profiles(stationState({}, { power_profile: { state: "balanced" } })), {
    requested: null, effective: "balanced",
  });
});

test("planner gates enabled actions and uses the same legacy warning on every save", () => {
  const read = stationState({ actuation: {
    allow_suspend: true, allow_scheduled_force_suspend: true, allow_poweroff: false,
  } });
  assert.deepEqual(rulePayload(read, { enabled: true, time: "23:45", action: "suspend_force" }), {
    enabled: true, time: "23:45", action: "suspend_force", warning_seconds: 1800, sync_legacy_helpers: true,
  });
  assert.equal(rulePayload(read, { enabled: true, time: "23:45", action: "suspend" }).warning_seconds, 600);
  assert.equal(rulePayload(read, { enabled: true, time: "23:45", action: "poweroff" }), null);
  assert.equal(rulePayload(read, { enabled: true, time: "24:00", action: "suspend" }), null);
  assert.equal(rulePayload(read, { enabled: false, time: "23:45", action: "poweroff" }).enabled, false);
});

test("daily countdown rolls over local midnight and never uses the browser timezone", () => {
  const start = Date.parse("2026-12-27T05:59:50Z");
  const end = nextDaily("00:01", "America/Mexico_City", start);
  assert.equal(new Date(end).toISOString(), "2026-12-27T06:01:00.000Z");
  assert.equal(countdown(end, start), "1 min 10 s");
  assert.equal(new Date(nextDaily("00:01", "America/Mexico_City", end)).toISOString(),
    "2026-12-28T06:01:00.000Z");
  assert.equal(nextDaily("02:30", "America/New_York", Date.parse("2026-03-08T05:00:00Z")), null);
  assert.equal(nextDaily("01:30", "America/New_York", Date.parse("2026-11-01T04:00:00Z")), null);
});

test("pending execution overrides the daily schedule and honors its ISO offset", () => {
  const now = Date.parse("2026-12-27T05:00:00Z");
  const rule = { enabled: true, action: "suspend_force", time: "00:30", time_zone: "America/Mexico_City" };
  const pending = { action: "suspend", state: "warning", execute_at: "2026-12-26T23:30:00-06:00" };
  const next = nextPower(stationState({ pending, rule }), "UTC", now);
  assert.equal(next.kind, "pending");
  assert.equal(next.at, Date.parse("2026-12-27T05:30:00Z"));
  const daily = nextPower(stationState({ rule, next_action_at: "0001-01-01T00:00:00Z" }), "UTC", now);
  assert.equal(daily.kind, "daily");
  assert.equal(daily.at, Date.parse("2026-12-27T06:30:00Z"));
});

test("history requests only mapped entities, translates changes, handles absence and API errors", async () => {
  const now = Date.parse("2026-12-27T12:00:00Z");
  const changes = [
    [{ entity_id: "sensor.renombrado", state: "idle", last_changed: "2026-12-26T12:00:00Z" },
      { state: "blocked", last_changed: "2026-12-27T10:10:00Z" },
      { state: "blocked", last_changed: "2026-12-27T10:20:00Z" }],
    [{ entity_id: "binary_sensor.regla", state: "on", last_changed: "2026-12-27T11:00:00Z" }],
    [{ entity_id: "sensor.otra", state: "eligible", last_changed: "2026-12-27T09:00:00Z" }],
  ];
  const station = { entities: { state: "sensor.renombrado", rule_enabled: "binary_sensor.regla" } };
  const labels = { blocked: "En uso o protegida" };
  const hass = { callApi: async (method, path) => {
    assert.equal(method, "GET");
    const query = new URLSearchParams(path.split("?")[1]);
    assert.equal(query.get("filter_entity_id"), "sensor.renombrado,binary_sensor.regla");
    return changes;
  } };
  assert.deepEqual(await loadHistory(hass, station, labels, now), [
    { at: Date.parse("2026-12-27T11:00:00Z"), label: "Horario diario", value: "Activado" },
    { at: Date.parse("2026-12-27T10:10:00Z"), label: "Estado", value: "En uso o protegida" },
  ]);
  assert.deepEqual(await loadHistory({}, { entities: {} }, labels, now), []);
  await assert.rejects(loadHistory({ callApi: async () => { throw new Error("sin recorder"); } },
    station, labels, now), /sin recorder/);
});
