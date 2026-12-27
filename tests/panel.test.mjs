import assert from "node:assert/strict";
import test from "node:test";
import {
  blockers, canRun, countdown, entityReader, timestamp, versions,
} from "../custom_components/wem/panel_assets/model.mjs";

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
