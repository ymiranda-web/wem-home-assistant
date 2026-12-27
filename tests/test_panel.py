"""Registro, rutas estáticas y resolución de entidades sin instalar Home Assistant."""

import importlib.util
import json
from pathlib import Path
import re
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch

COMPONENT = Path(__file__).resolve().parents[1] / "custom_components" / "wem"
MANIFEST = json.loads((COMPONENT / "manifest.json").read_text())


def load_panel():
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
    )
    stubs = {
        "homeassistant.components": components,
        "homeassistant.components.http": module(
            "homeassistant.components.http", StaticPathConfig=lambda *args: args
        ),
        "homeassistant.core": module(
            "homeassistant.core", HomeAssistant=object, callback=identity
        ),
        "homeassistant.helpers": helpers,
        "homeassistant.loader": module(
            "homeassistant.loader",
            async_get_integration=AsyncMock(
                return_value=SimpleNamespace(manifest=MANIFEST)
            ),
        ),
        "probatio": module("probatio", Required=lambda key: key),
        "test_wem": module("test_wem", __path__=[str(COMPONENT)]),
    }
    spec = importlib.util.spec_from_file_location(
        "test_wem.panel", COMPONENT / "panel.py"
    )
    panel = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, stubs):
        spec.loader.exec_module(panel)
    return panel


class PanelTests(unittest.IsolatedAsyncioTestCase):
    async def test_panel_registration_uses_same_origin_and_manifest_version(self):
        panel = load_panel()
        hass = SimpleNamespace(
            http=SimpleNamespace(async_register_static_paths=AsyncMock())
        )
        await panel.async_setup_panel(hass)

        routes = hass.http.async_register_static_paths.call_args.args[0]
        self.assertEqual(len(routes), 3)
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
        panel = load_panel()
        hass = SimpleNamespace(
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
