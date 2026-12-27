"""Registro, rutas estáticas y resolución de entidades sin instalar Home Assistant."""

import importlib.util
import asyncio
import json
from pathlib import Path
import re
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "wem"
MANIFEST = json.loads((COMPONENT / "manifest.json").read_text())


def load_code(file):
    def module(name, **attrs):
        result = ModuleType(name)
        result.__dict__.update(attrs)
        return result

    def identity(func):
        return func

    components = module(
        "homeassistant.components",
        panel_custom=SimpleNamespace(async_register_panel=AsyncMock()),
        websocket_api=SimpleNamespace(
            require_admin=identity,
            websocket_command=lambda schema: identity,
            async_register_command=Mock(),
        ),
    )
    helpers = module(
        "homeassistant.helpers",
        device_registry=SimpleNamespace(async_get=lambda hass: hass.devices),
        entity_registry=SimpleNamespace(
            async_get=lambda hass: hass.entities,
            async_entries_for_device=lambda entities, device_id: entities[device_id],
        ),
        config_validation=SimpleNamespace(string=str, boolean=bool),
    )
    stubs = {
        "homeassistant.components": components,
        "homeassistant.components.automation": module(
            "homeassistant.components.automation",
            automations_with_entity=lambda hass, helper: [],
        ),
        "homeassistant.components.http": module(
            "homeassistant.components.http", StaticPathConfig=lambda *args: args
        ),
        "homeassistant.components.mqtt": module(
            "homeassistant.components.mqtt",
            ReceiveMessage=object,
            async_subscribe=AsyncMock(),
            async_on_subscribe_done=Mock(),
            async_publish=AsyncMock(),
        ),
        "homeassistant.core": module(
            "homeassistant.core",
            Context=object,
            HomeAssistant=object,
            ServiceCall=object,
            SupportsResponse=SimpleNamespace(OPTIONAL="optional", NONE="none"),
            callback=identity,
        ),
        "homeassistant.helpers": helpers,
        "homeassistant.helpers.typing": module(
            "homeassistant.helpers.typing", ConfigType=dict
        ),
        "homeassistant.config_entries": module(
            "homeassistant.config_entries",
            ConfigEntry=object,
            ConfigEntryState=SimpleNamespace(LOADED="loaded"),
        ),
        "homeassistant.exceptions": module(
            "homeassistant.exceptions",
            HomeAssistantError=RuntimeError,
            ServiceValidationError=lambda **data: RuntimeError(data["translation_key"]),
            Unauthorized=PermissionError,
        ),
        "homeassistant.loader": module(
            "homeassistant.loader",
            async_get_integration=AsyncMock(
                return_value=SimpleNamespace(manifest=MANIFEST)
            ),
        ),
        "probatio": module(
            "probatio",
            Required=lambda key: key,
            Optional=lambda key: key,
            Schema=lambda value, **kwargs: value,
            Invalid=ValueError,
            PREVENT_EXTRA=object(),
        ),
        "test_wem": module("test_wem", __path__=[str(COMPONENT)]),
    }
    spec = importlib.util.spec_from_file_location(
        f"test_wem.{file}", COMPONENT / f"{file}.py"
    )
    panel = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, stubs):
        spec.loader.exec_module(panel)
    return panel


class PanelTests(unittest.IsolatedAsyncioTestCase):
    async def test_panel_registration_uses_same_origin_and_manifest_version(self):
        panel = load_code("panel")
        hass = SimpleNamespace(
            http=SimpleNamespace(async_register_static_paths=AsyncMock())
        )
        await panel.async_setup_panel(hass)

        routes = hass.http.async_register_static_paths.call_args.args[0]
        self.assertEqual(
            {Path(path).name for _, path, _ in routes},
            {
                "panel.mjs",
                "model.mjs",
                "schedule.mjs",
                "history.mjs",
                "panel.css",
            },
        )
        for route, path, cache in routes:
            self.assertEqual(route, f"/api/wem/panel/{Path(path).name}")
            self.assertEqual(Path(path).parent, COMPONENT / "panel_assets")
            self.assertTrue(Path(path).is_file())
            self.assertFalse(cache)
        args = panel.panel_custom.async_register_panel.call_args.kwargs
        self.assertEqual(args["frontend_url_path"], "wem-estacion")
        self.assertEqual(args["webcomponent_name"], "wem-station-panel")
        self.assertEqual(
            args["module_url"], f"/api/wem/panel/panel.mjs?v={MANIFEST['version']}"
        )
        self.assertEqual(args["config"], {"version": MANIFEST["version"]})
        self.assertTrue(args["require_admin"])
        panel.websocket_api.async_register_command.assert_called_once_with(
            hass, panel.ws_panel_info
        )

    def test_registry_isolated_by_device_and_uses_renamed_entity(self):
        panel = load_code("panel")
        hass = SimpleNamespace(
            states=SimpleNamespace(is_state=Mock(return_value=False)),
            devices=SimpleNamespace(
                async_get_device=Mock(
                    side_effect=lambda identifiers: (
                        SimpleNamespace(id="d1")
                        if identifiers == {("mqtt", "wem_alpha")}
                        else None
                    )
                )
            ),
            entities={
                "d1": [
                    SimpleNamespace(
                        platform="mqtt",
                        unique_id="wem_alpha_versions",
                        entity_id="sensor.version_renombrada",
                    ),
                    SimpleNamespace(
                        platform="mqtt",
                        unique_id="wem_beta_versions",
                        entity_id="sensor.otra",
                    ),
                    SimpleNamespace(
                        platform="template",
                        unique_id="wem_alpha_online",
                        entity_id="sensor.no_mqtt",
                    ),
                ]
            },
            config_entries=SimpleNamespace(
                async_loaded_entries=Mock(
                    return_value=[
                        SimpleNamespace(
                            entry_id="a",
                            data={"host_id": "alpha", "mac": "AA:BB:CC:DD:EE:FF"},
                            options={},
                        ),
                        SimpleNamespace(
                            entry_id="b",
                            data={"host_id": "beta"},
                            options={"name": "Segunda"},
                        ),
                    ]
                )
            ),
        )
        connection = SimpleNamespace(send_result=Mock())
        panel.ws_panel_info(hass, connection, {"id": 1})
        connection.send_result.assert_called_once_with(
            1,
            {
                "stations": [
                    {
                        "id": "a",
                        "name": "alpha",
                        "can_wake": True,
                        "entities": {"versions": "sensor.version_renombrada"},
                    },
                    {"id": "b", "name": "Segunda", "can_wake": False, "entities": {}},
                ]
            },
        )

    def test_browser_assets_have_no_external_urls(self):
        for file in (COMPONENT / "panel_assets").iterdir():
            with self.subTest(file=file.name):
                self.assertIsNone(
                    re.search(
                        r"""(?:https?:)?//[a-z0-9][\w.-]*\.[a-z]+""", file.read_text()
                    )
                )


class ControlTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.control = load_code("control")
        self.calls = []
        self.states = {}
        self.automation = "automation.horario_renombrado"

        async def service(domain, name, data, **kwargs):
            self.assertTrue(kwargs["blocking"])
            self.calls.append((domain, name, data))

        self.hass = SimpleNamespace(
            data={},
            states=SimpleNamespace(
                get=self.states.get,
                is_state=lambda entity, value: (
                    getattr(self.states.get(entity), "state", None) == value
                ),
            ),
            entities=SimpleNamespace(async_get_entity_id=Mock(return_value=None)),
            services=SimpleNamespace(async_call=service),
            loop=asyncio.get_running_loop(),
        )
        self.rule = {
            "enabled": True,
            "time": "23:45",
            "action": "suspend_force",
            "warning_seconds": 1800,
        }

    def install_helpers(self):
        control = self.control
        self.states.update(
            {
                control.LEGACY_HOST: SimpleNamespace(state="alpha"),
                control.RULE_ENABLED: SimpleNamespace(
                    state="off", attributes={"editable": True}
                ),
                control.RULE_TIME: SimpleNamespace(
                    state="22:30:00", attributes={"editable": True}
                ),
                control.RULE_ACTION: SimpleNamespace(
                    state="suspend",
                    attributes={
                        "options": ["suspend", "suspend_force", "poweroff"],
                        "editable": True,
                    },
                ),
                self.automation: SimpleNamespace(state="on"),
            }
        )
        self.hass.entities.async_get_entity_id.return_value = self.automation

    async def test_rule_pauses_legacy_automation_and_sends_exactly_once(self):
        self.install_helpers()

        async def send():
            self.calls.append(("wem", "set_rule", self.rule))
            return {"result": "completed"}

        result = await self.control.async_sync_daily_rule(
            self.hass, "alpha", self.rule, None, send
        )
        self.assertEqual(result["result"], "completed")
        self.assertEqual(
            self.calls,
            [
                (
                    "automation",
                    "turn_off",
                    {"entity_id": self.automation, "stop_actions": True},
                ),
                (
                    "input_datetime",
                    "set_datetime",
                    {"entity_id": self.control.RULE_TIME, "time": "23:45:00"},
                ),
                (
                    "input_select",
                    "select_option",
                    {"entity_id": self.control.RULE_ACTION, "option": "suspend_force"},
                ),
                ("input_boolean", "turn_on", {"entity_id": self.control.RULE_ENABLED}),
                ("wem", "set_rule", self.rule),
                ("automation", "turn_on", {"entity_id": self.automation}),
            ],
        )

    async def test_rule_without_helpers_and_other_station_do_not_touch_legacy(self):
        send = AsyncMock(return_value={"result": "completed"})
        await self.control.async_sync_daily_rule(
            self.hass, "alpha", self.rule, None, send
        )
        self.install_helpers()
        await self.control.async_sync_daily_rule(
            self.hass, "beta", self.rule, None, send
        )
        self.assertEqual(send.await_count, 2)
        self.assertEqual(self.calls, [])

    async def test_agent_rejects_rule_and_helpers_are_rolled_back_before_resuming(self):
        self.install_helpers()
        rejected = {"result": "rejected", "reason_code": "action_in_progress"}
        result = await self.control.async_sync_daily_rule(
            self.hass, "alpha", self.rule, None, AsyncMock(return_value=rejected)
        )
        self.assertEqual(result, rejected)
        self.assertEqual(
            self.calls[-4:],
            [
                ("input_boolean", "turn_off", {"entity_id": self.control.RULE_ENABLED}),
                (
                    "input_select",
                    "select_option",
                    {"entity_id": self.control.RULE_ACTION, "option": "suspend"},
                ),
                (
                    "input_datetime",
                    "set_datetime",
                    {"entity_id": self.control.RULE_TIME, "time": "22:30:00"},
                ),
                ("automation", "turn_on", {"entity_id": self.automation}),
            ],
        )

    async def test_rule_rejects_warning_that_would_change_on_restart(self):
        self.install_helpers()
        send = AsyncMock()
        for action, warning in [("suspend_force", 3600), ("poweroff", 1800)]:
            with (
                self.subTest(action=action),
                self.assertRaisesRegex(RuntimeError, "legacy_schedule_warning"),
            ):
                await self.control.async_sync_daily_rule(
                    self.hass,
                    "alpha",
                    {**self.rule, "action": action, "warning_seconds": warning},
                    None,
                    send,
                )
        send.assert_not_awaited()
        self.assertEqual(self.calls, [])

    async def test_disabling_rule_preserves_disabled_automation(self):
        self.install_helpers()
        self.states[self.automation].state = "off"
        self.states[self.control.RULE_ENABLED].state = "on"
        rule = {
            "enabled": False,
            "time": "22:30",
            "action": "suspend",
            "warning_seconds": 600,
        }
        send = AsyncMock(return_value={"result": "completed"})
        await self.control.async_sync_daily_rule(self.hass, "alpha", rule, None, send)
        self.assertEqual(
            self.calls,
            [
                ("input_boolean", "turn_off", {"entity_id": self.control.RULE_ENABLED}),
            ],
        )
        send.assert_awaited_once()

    def test_legacy_mac_never_applies_to_another_station(self):
        self.install_helpers()
        self.states[self.control.LEGACY_MAC] = SimpleNamespace(
            state="aa-bb-cc-dd-ee-ff"
        )
        self.assertEqual(
            self.control.legacy_wake_mac(self.hass, "alpha"), "AA:BB:CC:DD:EE:FF"
        )
        self.assertIsNone(self.control.legacy_wake_mac(self.hass, "beta"))

    async def test_mqtt_reply_ignores_other_commands_and_retained_messages(self):
        control = self.control
        unsub, unwatch = Mock(), Mock()
        control.async_subscribe.return_value = unsub
        control.async_on_subscribe_done.side_effect = lambda hass, topic, qos, ready: (
            ready(),
            unwatch,
        )[1]
        reply = {
            "schema": "wem.response.v1",
            "request_id": "expected",
            "result": "rejected",
        }

        async def send():
            receive = control.async_subscribe.call_args.args[2]
            receive(
                SimpleNamespace(
                    retain=True, payload=json.dumps({**reply, "result": "completed"})
                )
            )
            receive(
                SimpleNamespace(
                    retain=False, payload=json.dumps({**reply, "request_id": "other"})
                )
            )
            receive(SimpleNamespace(retain=False, payload="not json"))
            receive(SimpleNamespace(retain=False, payload=json.dumps(reply)))

        self.assertEqual(
            await control.async_command_reply(self.hass, "response", "expected", send),
            reply,
        )
        unsub.assert_called_once()
        unwatch.assert_called_once()

    async def test_mqtt_timeouts_distinguish_unsent_from_unconfirmed(self):
        control = self.control
        control.REPLY_TIMEOUT = 0.001
        unsub, unwatch = Mock(), Mock()
        control.async_subscribe.return_value = unsub
        control.async_on_subscribe_done.return_value = unwatch
        send = AsyncMock()
        self.assertEqual(
            (await control.async_command_reply(self.hass, "response", "id", send))[
                "result"
            ],
            "unavailable",
        )
        send.assert_not_awaited()
        control.async_on_subscribe_done.side_effect = lambda hass, topic, qos, ready: (
            ready(),
            unwatch,
        )[1]
        self.assertEqual(
            (await control.async_command_reply(self.hass, "response", "id", send))[
                "result"
            ],
            "timeout",
        )
        send.assert_awaited_once()
        self.assertEqual(unsub.call_count, 2)

    async def test_failed_helper_restore_leaves_automation_paused(self):
        self.install_helpers()

        async def service(domain, name, data, **kwargs):
            self.calls.append((domain, name, data))
            if data.get("option") == "suspend":
                raise RuntimeError("restore failed")

        self.hass.services.async_call = service
        send = AsyncMock(return_value={"result": "rejected"})
        with self.assertRaisesRegex(RuntimeError, "legacy_schedule_restore_failed"):
            await self.control.async_sync_daily_rule(
                self.hass, "alpha", self.rule, None, send
            )
        self.assertFalse(
            any(call[:2] == ("automation", "turn_on") for call in self.calls)
        )

    async def test_yaml_initial_values_cannot_override_a_confirmed_rule_on_restart(
        self,
    ):
        self.install_helpers()
        self.states[self.control.RULE_TIME].attributes["editable"] = False
        send = AsyncMock()
        with self.assertRaisesRegex(RuntimeError, "legacy_schedule_yaml"):
            await self.control.async_sync_daily_rule(
                self.hass, "alpha", self.rule, None, send
            )
        send.assert_not_awaited()
        self.assertEqual(self.calls, [])

    async def test_wem_services_keep_optional_response_and_sync_flag_stays_local(self):
        component = load_code("__init__")
        entry = SimpleNamespace(
            domain="wem", state="loaded", data={"host_id": "alpha"}, options={}
        )
        self.hass.config_entries = SimpleNamespace(async_get_entry=lambda key: entry)
        self.hass.auth = SimpleNamespace(
            async_get_user=AsyncMock(return_value=SimpleNamespace(is_admin=True))
        )
        self.hass.services.has_service = Mock(return_value=False)
        self.hass.services.async_register = Mock()
        component._async_register_services(self.hass)
        replies = {
            call.args[1]
            for call in self.hass.services.async_register.call_args_list
            if call.kwargs.get("supports_response") == "optional"
        }
        self.assertEqual(replies, {"request_suspend", "set_profile", "set_rule"})

        async def reply(hass, topic, request_id, publish):
            await publish()
            self.assertEqual(topic, "wem/v1/alpha/cmd/response")
            envelope = json.loads(component.async_publish.await_args.args[2])
            self.assertEqual(envelope["request_id"], request_id)
            self.assertEqual(envelope["params"], self.rule)
            return {"result": "completed"}

        component.async_command_reply = reply
        call = SimpleNamespace(
            data={
                **self.rule,
                "config_entry_id": "alpha-id",
                "sync_legacy_helpers": True,
            },
            context=SimpleNamespace(user_id="admin"),
            return_response=True,
        )
        response = await component._async_publish_command(self.hass, "set_rule", call)
        self.assertEqual(response, {"result": "completed"})
        self.hass.auth.async_get_user.return_value.is_admin = False
        with self.assertRaises(PermissionError):
            await component._async_publish_command(self.hass, "set_rule", call)
        component.async_publish.assert_awaited_once()
