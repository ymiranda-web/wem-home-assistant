"""Config flow y options flow de Workstation Energy Manager."""

from __future__ import annotations

from typing import Any, override

import probatio

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector

from .const import (
    CONF_COMMAND_TTL_SECONDS,
    CONF_HOST_ID,
    CONF_MAC,
    CONF_NAME,
    DEFAULT_OPTION_TTL_SECONDS,
    DOMAIN,
    MAX_OPTION_TTL_SECONDS,
    MIN_OPTION_TTL_SECONDS,
)
from .protocol import (
    ProtocolError,
    normalize_mac,
    resolve_entry_settings,
    validate_host_id,
    validate_option_ttl_seconds,
)

MQTT_DOMAIN = "mqtt"


def _mqtt_available(hass: HomeAssistant) -> bool:
    return bool(hass.config_entries.async_loaded_entries(MQTT_DOMAIN))


def _user_schema() -> probatio.Schema:
    return probatio.Schema(
        {
            probatio.Required(CONF_HOST_ID): selector.TextSelector(),
            probatio.Optional(CONF_NAME): selector.TextSelector(),
            probatio.Optional(CONF_MAC): selector.TextSelector(),
        }
    )


def _options_schema(settings: dict[str, Any]) -> probatio.Schema:
    return probatio.Schema(
        {
            probatio.Optional(
                CONF_NAME, default=settings["name"]
            ): selector.TextSelector(),
            probatio.Optional(
                CONF_MAC, default=settings["mac"]
            ): selector.TextSelector(),
            probatio.Required(
                CONF_COMMAND_TTL_SECONDS,
                default=settings["command_ttl_seconds"],
            ): selector.NumberSelector(
                selector.NumberSelectorConfig(
                    min=MIN_OPTION_TTL_SECONDS,
                    max=MAX_OPTION_TTL_SECONDS,
                    step=1,
                    mode=selector.NumberSelectorMode.BOX,
                    unit_of_measurement="s",
                )
            ),
        }
    )


def _coerce_ttl(value: Any) -> Any:
    if isinstance(value, float) and value.is_integer():
        return int(value)
    return value


class WemConfigFlow(ConfigFlow, domain=DOMAIN):
    """Configura una estación WEM mediante su host_id."""

    VERSION = 1
    MINOR_VERSION = 1

    @staticmethod
    @callback
    @override
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Devuelve el options flow para editar nombre, MAC y TTL."""
        return WemOptionsFlow()

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Solicita host_id, nombre visible y MAC opcional."""
        if not _mqtt_available(self.hass):
            return self.async_abort(reason="mqtt_not_configured")

        errors: dict[str, str] = {}
        if user_input is not None:
            try:
                host_id = validate_host_id(user_input.get(CONF_HOST_ID, ""))
            except ProtocolError:
                errors[CONF_HOST_ID] = "invalid_host_id"

            raw_name = user_input.get(CONF_NAME, "")
            name = raw_name.strip() if isinstance(raw_name, str) else ""

            raw_mac = user_input.get(CONF_MAC, "")
            mac = ""
            if isinstance(raw_mac, str) and raw_mac.strip():
                try:
                    mac = normalize_mac(raw_mac)
                except ProtocolError:
                    errors[CONF_MAC] = "invalid_mac"

            if not errors:
                await self.async_set_unique_id(host_id)
                self._abort_if_unique_id_configured()
                display_name = name or host_id
                return self.async_create_entry(
                    title=display_name,
                    data={CONF_HOST_ID: host_id},
                    options={
                        CONF_NAME: display_name,
                        CONF_MAC: mac,
                        CONF_COMMAND_TTL_SECONDS: DEFAULT_OPTION_TTL_SECONDS,
                    },
                )

        return self.async_show_form(
            step_id="user",
            data_schema=_user_schema(),
            errors=errors,
        )


class WemOptionsFlow(OptionsFlow):
    """Edita nombre visible, MAC de Wake-on-LAN y TTL de comandos."""

    @override
    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Muestra y guarda las opciones de la entrada."""
        entry = self.config_entry
        try:
            current = resolve_entry_settings(entry.data, entry.options)
        except ProtocolError:
            current = {
                "host_id": entry.unique_id or entry.title,
                "name": entry.title,
                "mac": "",
                "command_ttl_seconds": DEFAULT_OPTION_TTL_SECONDS,
            }

        errors: dict[str, str] = {}
        if user_input is not None:
            raw_name = user_input.get(CONF_NAME, "")
            name = raw_name.strip() if isinstance(raw_name, str) else ""

            raw_mac = user_input.get(CONF_MAC, "")
            mac = ""
            if isinstance(raw_mac, str) and raw_mac.strip():
                try:
                    mac = normalize_mac(raw_mac)
                except ProtocolError:
                    errors[CONF_MAC] = "invalid_mac"

            try:
                ttl = validate_option_ttl_seconds(
                    _coerce_ttl(
                        user_input.get(
                            CONF_COMMAND_TTL_SECONDS,
                            current["command_ttl_seconds"],
                        )
                    )
                )
            except ProtocolError:
                errors[CONF_COMMAND_TTL_SECONDS] = "invalid_ttl"

            if not errors:
                options = {
                    CONF_NAME: name or current["host_id"],
                    CONF_MAC: mac,
                    CONF_COMMAND_TTL_SECONDS: ttl,
                }
                title = options[CONF_NAME]
                if entry.title != title:
                    self.hass.config_entries.async_update_entry(entry, title=title)
                return self.async_create_entry(title="", data=options)

        return self.async_show_form(
            step_id="init",
            data_schema=_options_schema(current),
            errors=errors,
        )
