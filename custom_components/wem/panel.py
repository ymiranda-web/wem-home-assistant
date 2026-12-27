"""Panel WEM autocontenido y resolución de entidades MQTT por estación."""

from __future__ import annotations

from pathlib import Path

import probatio

from homeassistant.components import panel_custom, websocket_api
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry, entity_registry
from homeassistant.loader import async_get_integration

from .const import DOMAIN
from .control import legacy_wake_mac
from .protocol import resolve_entry_settings

PANEL_PATH = "wem-estacion"
ASSET_PATH = "/api/wem/panel"
ASSET_DIR = Path(__file__).with_name("panel_assets")
ASSETS = ("panel.mjs", "model.mjs", "schedule.mjs", "history.mjs", "panel.css")


@websocket_api.require_admin
@websocket_api.websocket_command({probatio.Required("type"): "wem/panel_info"})
@callback
def ws_panel_info(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict
) -> None:
    """Relaciona cada entrada cargada con su dispositivo MQTT, sin exponer la MAC."""
    devices = device_registry.async_get(hass)
    entities = entity_registry.async_get(hass)
    stations = []
    for entry in hass.config_entries.async_loaded_entries(DOMAIN):
        settings = resolve_entry_settings(entry.data, entry.options)
        prefix = f"wem_{settings['host_id']}"
        device = devices.async_get_device(identifiers={("mqtt", prefix)})
        mapping = {}
        if device is not None:
            for entity in entity_registry.async_entries_for_device(entities, device.id):
                if entity.platform == "mqtt" and entity.unique_id.startswith(
                    prefix + "_"
                ):
                    mapping[entity.unique_id.removeprefix(prefix + "_")] = (
                        entity.entity_id
                    )
        stations.append(
            {
                "id": entry.entry_id,
                "name": settings["name"],
                "can_wake": bool(
                    settings["mac"] or legacy_wake_mac(hass, settings["host_id"])
                ),
                "entities": mapping,
            }
        )
    connection.send_result(msg["id"], {"stations": stations})


async def async_setup_panel(hass: HomeAssistant) -> None:
    """Registra solo los archivos del panel, nunca el directorio del componente."""
    integration = await async_get_integration(hass, DOMAIN)
    version = integration.manifest["version"]
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(f"{ASSET_PATH}/{name}", str(ASSET_DIR / name), False)
            for name in ASSETS
        ]
    )
    websocket_api.async_register_command(hass, ws_panel_info)
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_PATH,
        webcomponent_name="wem-station-panel",
        sidebar_title="WEM · Estación",
        sidebar_icon="mdi:desktop-tower-monitor",
        module_url=f"{ASSET_PATH}/panel.mjs?v={version}",
        require_admin=True,
        config={"version": version},
    )
