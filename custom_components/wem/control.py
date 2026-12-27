"""Respuestas MQTT correlacionadas y compatibilidad con el horario anterior."""

from __future__ import annotations

import asyncio
from collections.abc import Callable, Coroutine
import json
from typing import Any

from homeassistant.components.automation import automations_with_entity
from homeassistant.components.mqtt import (
    ReceiveMessage,
    async_on_subscribe_done,
    async_subscribe,
)
from homeassistant.core import Context, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import entity_registry

from .protocol import DOMAIN, ProtocolError, normalize_mac

LEGACY_HOST = "input_text.wem_host_id"
LEGACY_MAC = "input_text.wem_wol_mac"
LEGACY_AUTOMATION = "wem_apply_schedule_rule"
LEGACY_AUTOMATION_ENTITY = "automation.wem_aplicar_horario_al_agente"
RULE_ENABLED = "input_boolean.wem_schedule_enabled"
RULE_TIME = "input_datetime.wem_schedule_time"
RULE_ACTION = "input_select.wem_schedule_action"
REPLY_TIMEOUT = 8


def legacy_wake_mac(hass: HomeAssistant, host: str) -> str | None:
    """Recupera una MAC anterior solo si pertenece a la estación indicada."""
    if not hass.states.is_state(LEGACY_HOST, host):
        return None
    if (state := hass.states.get(LEGACY_MAC)) is not None:
        try:
            return normalize_mac(state.state)
        except ProtocolError:
            pass
    return None


async def async_command_reply(
    hass: HomeAssistant,
    topic: str,
    request_id: str,
    publish: Callable[[], Coroutine[Any, Any, None]],
) -> dict[str, Any]:
    """Espera la primera respuesta del agente a este comando, no la ejecución."""
    reply = hass.loop.create_future()
    ready = asyncio.Event()

    @callback
    def receive(message: ReceiveMessage) -> None:
        if reply.done() or message.retain:
            return
        try:
            data = json.loads(message.payload)
        except (ValueError, TypeError):
            return
        if (
            isinstance(data, dict)
            and data.get("schema") == "wem.response.v1"
            and data.get("request_id") == request_id
            and data.get("result") in ("accepted", "completed", "failed", "rejected")
        ):
            reply.set_result(data)

    unsubscribe = await async_subscribe(hass, topic, receive, qos=1)
    try:
        unwatch = async_on_subscribe_done(hass, topic, 1, ready.set)
        try:
            await asyncio.wait_for(ready.wait(), REPLY_TIMEOUT)
        except TimeoutError:
            return {
                "result": "unavailable",
                "reason_code": "response_channel_unavailable",
            }
        finally:
            unwatch()
        await publish()
        try:
            return await asyncio.wait_for(reply, REPLY_TIMEOUT)
        except TimeoutError:
            return {"result": "timeout", "reason_code": "no_agent_response"}
    finally:
        unsubscribe()
        reply.cancel()


def _legacy_error(key: str) -> ServiceValidationError:
    return ServiceValidationError(translation_domain=DOMAIN, translation_key=key)


async def async_sync_daily_rule(
    hass: HomeAssistant,
    host: str,
    params: dict[str, Any],
    context: Context,
    send: Callable[[], Coroutine[Any, Any, dict[str, Any]]],
) -> dict[str, Any]:
    """Aplica una vez la regla, sin publicar estados intermedios de los helpers."""
    if not hass.states.is_state(LEGACY_HOST, host):
        return await send()

    lock = hass.data.setdefault(f"{DOMAIN}_legacy_schedule_lock", asyncio.Lock())
    async with lock:
        enabled, time, action = (
            hass.states.get(entity_id)
            for entity_id in (RULE_ENABLED, RULE_TIME, RULE_ACTION)
        )
        automation = entity_registry.async_get(hass).async_get_entity_id(
            "automation", "automation", LEGACY_AUTOMATION
        )
        if automation is None and all(
            LEGACY_AUTOMATION_ENTITY in automations_with_entity(hass, helper)
            for helper in (RULE_ENABLED, RULE_TIME, RULE_ACTION)
        ):
            automation = LEGACY_AUTOMATION_ENTITY
        if enabled is None and time is None and action is None and automation is None:
            return await send()
        if (
            enabled is None
            or enabled.state not in ("on", "off")
            or time is None
            or time.state in ("unknown", "unavailable")
            or action is None
            or action.state not in action.attributes.get("options", ())
            or params.get("action") not in action.attributes.get("options", ())
            or len(time.state) != 8
        ):
            raise _legacy_error("legacy_schedule_unavailable")

        # La automatización heredada reconstruye este aviso cada vez que se ejecuta.
        warning = 1800 if params["action"] == "suspend_force" else 600
        if params.get("warning_seconds") != warning:
            raise _legacy_error("legacy_schedule_warning")
        if automation is not None and (
            not hass.states.is_state(automation, "on")
            and not hass.states.is_state(automation, "off")
        ):
            raise _legacy_error("legacy_schedule_unavailable")
        active = automation is not None and hass.states.is_state(automation, "on")
        if active and any(
            helper.attributes.get("editable") is False
            for helper in (enabled, time, action)
        ):
            # Un inicial YAML puede prevalecer sobre el estado guardado al arrancar.
            raise _legacy_error("legacy_schedule_yaml")

        async def call(domain: str, service: str, entity_id: str, **data: Any) -> None:
            await hass.services.async_call(
                domain,
                service,
                {"entity_id": entity_id, **data},
                blocking=True,
                context=context,
            )

        desired_enabled = "on" if params["enabled"] else "off"
        desired_time = params["time"] + ":00"
        changes = [
            (
                "input_datetime",
                "set_datetime",
                RULE_TIME,
                "time",
                time.state,
                desired_time,
            ),
            (
                "input_select",
                "select_option",
                RULE_ACTION,
                "option",
                action.state,
                params["action"],
            ),
        ]
        changed = []
        enabled_changed = False
        paused = False
        try:
            if active:
                await call("automation", "turn_off", automation, stop_actions=True)
                paused = True
            for domain, service, entity_id, field, previous, desired in changes:
                if previous != desired:
                    changed.append((domain, service, entity_id, field, previous))
                    await call(domain, service, entity_id, **{field: desired})
            if enabled.state != desired_enabled:
                enabled_changed = True
                await call("input_boolean", f"turn_{desired_enabled}", RULE_ENABLED)
            response = await send()
            if response["result"] == "completed":
                changed.clear()
                enabled_changed = False
            return response
        finally:
            restore_failed = False
            if enabled_changed:
                try:
                    await call("input_boolean", f"turn_{enabled.state}", RULE_ENABLED)
                except HomeAssistantError:
                    restore_failed = True
            for domain, service, entity_id, field, previous in reversed(changed):
                try:
                    await call(domain, service, entity_id, **{field: previous})
                except HomeAssistantError:
                    restore_failed = True
            if paused and not restore_failed:
                try:
                    await call("automation", "turn_on", automation)
                except HomeAssistantError:
                    restore_failed = True
            if restore_failed:
                raise _legacy_error("legacy_schedule_restore_failed")
