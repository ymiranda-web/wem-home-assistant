"""Integración Workstation Energy Manager (WEM) para Home Assistant."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import probatio

from homeassistant.components.mqtt import async_publish
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, SupportsResponse, callback
from homeassistant.exceptions import (
    HomeAssistantError,
    ServiceValidationError,
    Unauthorized,
)
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .const import (
    ALL_SERVICES,
    ATTR_CONFIG_ENTRY_ID,
    CONF_ACTION,
    CONF_DURATION_MINUTES,
    CONF_DURATION_SECONDS,
    CONF_ENABLED,
    CONF_LEASE_ID,
    CONF_MAC,
    CONF_PROFILE,
    CONF_REASON,
    CONF_TIME,
    CONF_TTL_MINUTES,
    CONF_WARNING_SECONDS,
    DOMAIN,
    MAX_KEEP_AWAKE_MINUTES,
    MAX_KEEP_AWAKE_SECONDS,
    MAX_RULE_WARNING_SECONDS,
    PROFILE_OPTIONS,
    PROFILE_TTL_MINUTES,
    RULE_ACTIONS,
    SERVICE_CANCEL_PENDING_SUSPEND,
    SERVICE_KEEP_AWAKE,
    SERVICE_REFRESH_STATUS,
    SERVICE_RELEASE_OWN_LEASE,
    SERVICE_REQUEST_DIAGNOSTICS,
    SERVICE_REQUEST_SUSPEND,
    SERVICE_SET_MODE_OBSERVE_ONLY,
    SERVICE_SET_PROFILE,
    SERVICE_SET_RULE,
    SERVICE_WAKE_ON_LAN,
)
from .control import async_command_reply, async_sync_daily_rule, legacy_wake_mac
from .protocol import (
    ProtocolError,
    build_service_command,
    build_topics,
    encode_command,
    normalize_mac,
    resolve_entry_settings,
)
from .panel import async_setup_panel

SYNC_LEGACY_HELPERS = "sync_legacy_helpers"
RESPONSE_SERVICES = {SERVICE_REQUEST_SUSPEND, SERVICE_SET_PROFILE, SERVICE_SET_RULE}


def _int_range(min_value: int, max_value: int) -> Callable[[Any], int]:
    def _validate(value: Any) -> int:
        if isinstance(value, bool):
            raise probatio.Invalid("expected an integer")
        if isinstance(value, float) and not value.is_integer():
            raise probatio.Invalid("expected an integer")
        try:
            number = int(value)
        except (TypeError, ValueError) as err:
            raise probatio.Invalid("expected an integer") from err
        if not min_value <= number <= max_value:
            raise probatio.Invalid(f"value must be between {min_value} and {max_value}")
        return number

    return _validate


def _one_of(options: tuple[str, ...]) -> Callable[[Any], str]:
    def _validate(value: Any) -> str:
        if not isinstance(value, str) or value not in options:
            raise probatio.Invalid("value must be one of: " + ", ".join(options))
        return value

    return _validate


def _int_choice(options: tuple[int, ...]) -> Callable[[Any], int]:
    def _validate(value: Any) -> int:
        if isinstance(value, bool):
            raise probatio.Invalid("expected an integer")
        if isinstance(value, float) and not value.is_integer():
            raise probatio.Invalid("expected an integer")
        try:
            number = int(value)
        except (TypeError, ValueError) as err:
            raise probatio.Invalid("expected an integer") from err
        if number not in options:
            raise probatio.Invalid(
                "value must be one of: " + ", ".join(str(option) for option in options)
            )
        return number

    return _validate


def _schema(fields: dict[Any, Any]) -> probatio.Schema:
    return probatio.Schema(fields, extra=probatio.PREVENT_EXTRA)


SERVICE_SCHEMAS: dict[str, probatio.Schema] = {
    SERVICE_CANCEL_PENDING_SUSPEND: _schema(
        {probatio.Optional(ATTR_CONFIG_ENTRY_ID): cv.string}
    ),
    SERVICE_REQUEST_SUSPEND: _schema(
        {
            probatio.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
            probatio.Optional(CONF_REASON): cv.string,
        }
    ),
    SERVICE_KEEP_AWAKE: _schema(
        {
            probatio.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
            probatio.Optional(CONF_DURATION_MINUTES): _int_range(
                1, MAX_KEEP_AWAKE_MINUTES
            ),
            probatio.Optional(CONF_DURATION_SECONDS): _int_range(
                1, MAX_KEEP_AWAKE_SECONDS
            ),
            probatio.Optional(CONF_REASON): cv.string,
        }
    ),
    SERVICE_RELEASE_OWN_LEASE: _schema(
        {
            probatio.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
            probatio.Optional(CONF_LEASE_ID): cv.string,
        }
    ),
    SERVICE_SET_PROFILE: _schema(
        {
            probatio.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
            probatio.Required(CONF_PROFILE): _one_of(PROFILE_OPTIONS),
            probatio.Optional(CONF_TTL_MINUTES): _int_choice(PROFILE_TTL_MINUTES),
            probatio.Optional(CONF_REASON): cv.string,
        }
    ),
    SERVICE_SET_RULE: _schema(
        {
            probatio.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
            probatio.Optional(SYNC_LEGACY_HELPERS): cv.boolean,
            probatio.Required(CONF_ENABLED): cv.boolean,
            probatio.Optional(CONF_TIME): cv.string,
            probatio.Optional(CONF_ACTION): _one_of(RULE_ACTIONS),
            probatio.Optional(CONF_WARNING_SECONDS): _int_range(
                0, MAX_RULE_WARNING_SECONDS
            ),
        }
    ),
    SERVICE_SET_MODE_OBSERVE_ONLY: _schema(
        {probatio.Optional(ATTR_CONFIG_ENTRY_ID): cv.string}
    ),
    SERVICE_REFRESH_STATUS: _schema(
        {probatio.Optional(ATTR_CONFIG_ENTRY_ID): cv.string}
    ),
    SERVICE_REQUEST_DIAGNOSTICS: _schema(
        {probatio.Optional(ATTR_CONFIG_ENTRY_ID): cv.string}
    ),
    SERVICE_WAKE_ON_LAN: _schema(
        {
            probatio.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
            probatio.Optional(CONF_MAC): cv.string,
        }
    ),
}


def _validation_error(error: Exception | str) -> ServiceValidationError:
    return ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key="validation_error",
        translation_placeholders={"error": str(error)},
    )


def _resolve_entry(
    hass: HomeAssistant, config_entry_id: str | None = None
) -> ConfigEntry:
    if config_entry_id:
        entry = hass.config_entries.async_get_entry(config_entry_id)
        if entry is None or entry.domain != DOMAIN:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="entry_not_found",
            )
        if entry.state is not ConfigEntryState.LOADED:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="entry_not_loaded",
            )
        return entry

    loaded = hass.config_entries.async_loaded_entries(DOMAIN)
    if not loaded:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="no_loaded_entry",
        )
    if len(loaded) > 1:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="multiple_entries",
        )
    return loaded[0]


async def _async_publish_command(
    hass: HomeAssistant, service: str, call: ServiceCall
) -> dict[str, Any] | None:
    entry = _resolve_entry(hass, call.data.get(ATTR_CONFIG_ENTRY_ID))
    sync_helpers = call.data.get(SYNC_LEGACY_HELPERS, False)
    if sync_helpers:
        user = (
            await hass.auth.async_get_user(call.context.user_id)
            if call.context.user_id
            else None
        )
        if user is None or not user.is_admin:
            raise Unauthorized
    try:
        settings = resolve_entry_settings(entry.data, entry.options)
        data = {
            key: value
            for key, value in call.data.items()
            if key not in (ATTR_CONFIG_ENTRY_ID, SYNC_LEGACY_HELPERS)
        }
        if (
            sync_helpers
            and not {CONF_TIME, CONF_ACTION, CONF_WARNING_SECONDS} <= data.keys()
        ):
            raise ProtocolError(
                "indica la hora, la acción y el aviso para sincronizar el horario"
            )
        command = build_service_command(
            service,
            data,
            ttl_seconds=settings["command_ttl_seconds"],
        )
        topics = build_topics(settings["host_id"])
    except ProtocolError as err:
        raise _validation_error(err) from err

    async def publish() -> None:
        fresh = build_service_command(
            service,
            data,
            ttl_seconds=settings["command_ttl_seconds"],
            request_id=command["request_id"],
        )
        await async_publish(
            hass,
            topics.command,
            encode_command(fresh),
            qos=1,
            retain=False,
            encoding="utf-8",
        )

    async def send() -> dict[str, Any]:
        return await async_command_reply(
            hass, topics.response, command["request_id"], publish
        )

    try:
        if sync_helpers:
            # El orden y el resultado se gestionan en Core aunque se cierre el panel.
            response = await async_sync_daily_rule(
                hass, settings["host_id"], command["params"], call.context, send
            )
            if call.return_response:
                return response
            if response["result"] != "completed":
                raise ServiceValidationError(
                    translation_domain=DOMAIN, translation_key="rule_unconfirmed"
                )
        elif call.return_response:
            return await send()
        else:
            await publish()
    except ServiceValidationError:
        raise
    except HomeAssistantError as err:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="publish_failed",
            translation_placeholders={"error": str(err)},
        ) from err
    return None


async def _async_wake_on_lan(hass: HomeAssistant, call: ServiceCall) -> None:
    raw_mac = call.data.get(CONF_MAC)
    mac_source: Any = raw_mac
    if not (isinstance(mac_source, str) and mac_source.strip()):
        entry = _resolve_entry(hass, call.data.get(ATTR_CONFIG_ENTRY_ID))
        try:
            settings = resolve_entry_settings(entry.data, entry.options)
        except ProtocolError as err:
            raise _validation_error(err) from err
        mac_source = settings["mac"] or legacy_wake_mac(hass, settings["host_id"])
        if not mac_source:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="missing_mac",
            )

    try:
        mac = normalize_mac(mac_source)
    except ProtocolError as err:
        raise _validation_error(err) from err

    try:
        await hass.services.async_call(
            "wake_on_lan",
            "send_magic_packet",
            {"mac": mac},
            blocking=True,
        )
    except HomeAssistantError as err:
        raise ServiceValidationError(
            translation_domain=DOMAIN,
            translation_key="wol_failed",
            translation_placeholders={"error": str(err)},
        ) from err


def _make_command_handler(
    hass: HomeAssistant, service: str
) -> Callable[[ServiceCall], Any]:
    async def _handler(call: ServiceCall) -> dict[str, Any] | None:
        return await _async_publish_command(hass, service, call)

    return _handler


@callback
def _async_register_services(hass: HomeAssistant) -> None:
    for service_name, schema in SERVICE_SCHEMAS.items():
        if service_name == SERVICE_WAKE_ON_LAN:
            continue
        if hass.services.has_service(DOMAIN, service_name):
            continue
        hass.services.async_register(
            DOMAIN,
            service_name,
            _make_command_handler(hass, service_name),
            schema=schema,
            supports_response=(
                SupportsResponse.OPTIONAL
                if service_name in RESPONSE_SERVICES
                else SupportsResponse.NONE
            ),
        )

    if not hass.services.has_service(DOMAIN, SERVICE_WAKE_ON_LAN):

        async def _wake_on_lan_handler(call: ServiceCall) -> None:
            await _async_wake_on_lan(hass, call)

        hass.services.async_register(
            DOMAIN,
            SERVICE_WAKE_ON_LAN,
            _wake_on_lan_handler,
            schema=SERVICE_SCHEMAS[SERVICE_WAKE_ON_LAN],
        )


@callback
def _async_remove_services(hass: HomeAssistant) -> None:
    for service_name in ALL_SERVICES:
        if hass.services.has_service(DOMAIN, service_name):
            hass.services.async_remove(DOMAIN, service_name)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Registra los servicios y los recursos del panel."""
    _async_register_services(hass)
    await async_setup_panel(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Prepara una entrada; los servicios se registran de forma idempotente."""
    _async_register_services(hass)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Limpia los servicios cuando se descarga la última entrada cargada."""
    if not hass.config_entries.async_loaded_entries(DOMAIN):
        _async_remove_services(hass)
    return True
