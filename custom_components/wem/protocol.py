"""Lógica pura del protocolo MQTT de Workstation Energy Manager (WEM).

Este módulo no importa Home Assistant ni dependencias externas. Replica el
contrato ``wem.command.v1`` que valida ``wem-agent``: acciones permitidas,
parámetros exactos, TTL corto, timestamps RFC3339 en UTC y JSON determinista.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import re
from typing import Any
import uuid

DOMAIN = "wem"

COMMAND_SCHEMA = "wem.command.v1"
RESPONSE_SCHEMA = "wem.response.v1"
DEFAULT_DISCOVERY_PREFIX = "homeassistant"

DEFAULT_TTL_SECONDS = 30
MIN_TTL_SECONDS = 1
MAX_TTL_SECONDS = 120

DEFAULT_OPTION_TTL_SECONDS = 30
MIN_OPTION_TTL_SECONDS = 5
MAX_OPTION_TTL_SECONDS = 120

HOST_ID_MAX_LENGTH = 48
HOST_ID_RE = re.compile(r"[a-z0-9][a-z0-9_-]{0,47}")
DISCOVERY_PREFIX_RE = re.compile(r"[A-Za-z0-9_-]{1,64}")
REQUEST_ID_RE = re.compile(r"[A-Za-z0-9._:-]{4,64}")
TIME_RE = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d")
MAC_HEX_RE = re.compile(r"[0-9A-Fa-f]{12}")
MAC_SEPARATED_RE = re.compile(
    r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}"
    r"|(?:[0-9A-Fa-f]{2}-){5}[0-9A-Fa-f]{2}"
    r"|(?:[0-9A-Fa-f]{2}\.){5}[0-9A-Fa-f]{2}"
)

ACTION_REQUEST_SUSPEND = "request_suspend"
ACTION_REQUEST_POWER_OFF = "request_poweroff"
ACTION_SCHEDULE_SUSPEND_WHEN_IDLE = "schedule_suspend_when_idle"
ACTION_SCHEDULE_POWER_OFF_WHEN_IDLE = "schedule_poweroff_when_idle"
ACTION_CANCEL_PENDING_SUSPEND = "cancel_pending_suspend"
ACTION_KEEP_AWAKE = "keep_awake"
ACTION_RELEASE_OWN_LEASE = "release_own_lease"
ACTION_SET_PROFILE = "set_profile"
ACTION_SET_MODE = "set_mode"
ACTION_SET_RULE = "set_rule"
ACTION_REFRESH_STATUS = "refresh_status"
ACTION_REQUEST_DIAGNOSTICS = "request_diagnostics"

ALLOWED_ACTIONS = frozenset(
    {
        ACTION_REQUEST_SUSPEND,
        ACTION_REQUEST_POWER_OFF,
        ACTION_SCHEDULE_SUSPEND_WHEN_IDLE,
        ACTION_SCHEDULE_POWER_OFF_WHEN_IDLE,
        ACTION_CANCEL_PENDING_SUSPEND,
        ACTION_KEEP_AWAKE,
        ACTION_RELEASE_OWN_LEASE,
        ACTION_SET_PROFILE,
        ACTION_SET_MODE,
        ACTION_SET_RULE,
        ACTION_REFRESH_STATUS,
        ACTION_REQUEST_DIAGNOSTICS,
    }
)

PARAM_KEYS = frozenset(
    {
        "delay_seconds",
        "warning_seconds",
        "duration_seconds",
        "reason",
        "lease_id",
        "profile",
        "ttl_minutes",
        "observe_only",
        "enabled",
        "time",
        "action",
    }
)

ALLOWED_PARAMS: dict[str, frozenset[str]] = {
    ACTION_REQUEST_SUSPEND: frozenset({"delay_seconds", "reason"}),
    ACTION_REQUEST_POWER_OFF: frozenset({"delay_seconds", "reason"}),
    ACTION_SCHEDULE_SUSPEND_WHEN_IDLE: frozenset({"warning_seconds", "reason"}),
    ACTION_SCHEDULE_POWER_OFF_WHEN_IDLE: frozenset({"warning_seconds", "reason"}),
    ACTION_CANCEL_PENDING_SUSPEND: frozenset(),
    ACTION_KEEP_AWAKE: frozenset({"duration_seconds", "reason"}),
    ACTION_RELEASE_OWN_LEASE: frozenset({"lease_id"}),
    ACTION_SET_PROFILE: frozenset({"profile", "ttl_minutes", "reason"}),
    ACTION_SET_MODE: frozenset({"observe_only"}),
    ACTION_SET_RULE: frozenset(
        {"enabled", "time", "action", "warning_seconds", "reason"}
    ),
    ACTION_REFRESH_STATUS: frozenset(),
    ACTION_REQUEST_DIAGNOSTICS: frozenset(),
}

PROFILE_OPTIONS = ("auto", "power-saver", "balanced", "performance")
PROFILE_TTL_MINUTES = (30, 60, 120, 240)
ALLOWED_PROFILE_TTL_MINUTES = frozenset({0, 30, 60, 120, 240})
RULE_ACTIONS = ("suspend", "poweroff", "suspend_force")

MAX_DELAY_SECONDS = 3600
MAX_SCHEDULE_WARNING_SECONDS = 3600
MAX_RULE_WARNING_SECONDS = 7200
MIN_FORCE_WARNING_SECONDS = 1800
MAX_KEEP_AWAKE_SECONDS = 86400
MAX_KEEP_AWAKE_MINUTES = MAX_KEEP_AWAKE_SECONDS // 60
MAX_REASON_CHARS = 200
MAX_LEASE_ID_CHARS = 128
MAX_PROFILE_CHARS = 64
MAX_TIME_CHARS = 16
MAX_RULE_ACTION_CHARS = 32

SERVICE_CANCEL_PENDING_SUSPEND = "cancel_pending_suspend"
SERVICE_REQUEST_SUSPEND = "request_suspend"
SERVICE_KEEP_AWAKE = "keep_awake"
SERVICE_RELEASE_OWN_LEASE = "release_own_lease"
SERVICE_SET_PROFILE = "set_profile"
SERVICE_SET_RULE = "set_rule"
SERVICE_SET_MODE_OBSERVE_ONLY = "set_mode_observe_only"
SERVICE_REFRESH_STATUS = "refresh_status"
SERVICE_REQUEST_DIAGNOSTICS = "request_diagnostics"
SERVICE_WAKE_ON_LAN = "wake_on_lan"

MQTT_SERVICES = (
    SERVICE_CANCEL_PENDING_SUSPEND,
    SERVICE_REQUEST_SUSPEND,
    SERVICE_KEEP_AWAKE,
    SERVICE_RELEASE_OWN_LEASE,
    SERVICE_SET_PROFILE,
    SERVICE_SET_RULE,
    SERVICE_SET_MODE_OBSERVE_ONLY,
    SERVICE_REFRESH_STATUS,
    SERVICE_REQUEST_DIAGNOSTICS,
)
ALL_SERVICES = (*MQTT_SERVICES, SERVICE_WAKE_ON_LAN)

SERVICE_TO_ACTION: dict[str, str] = {
    SERVICE_CANCEL_PENDING_SUSPEND: ACTION_CANCEL_PENDING_SUSPEND,
    SERVICE_REQUEST_SUSPEND: ACTION_REQUEST_SUSPEND,
    SERVICE_KEEP_AWAKE: ACTION_KEEP_AWAKE,
    SERVICE_RELEASE_OWN_LEASE: ACTION_RELEASE_OWN_LEASE,
    SERVICE_SET_PROFILE: ACTION_SET_PROFILE,
    SERVICE_SET_RULE: ACTION_SET_RULE,
    SERVICE_SET_MODE_OBSERVE_ONLY: ACTION_SET_MODE,
    SERVICE_REFRESH_STATUS: ACTION_REFRESH_STATUS,
    SERVICE_REQUEST_DIAGNOSTICS: ACTION_REQUEST_DIAGNOSTICS,
}

ATTR_CONFIG_ENTRY_ID = "config_entry_id"

SERVICE_FIELDS: dict[str, frozenset[str]] = {
    SERVICE_CANCEL_PENDING_SUSPEND: frozenset(),
    SERVICE_REQUEST_SUSPEND: frozenset({"reason"}),
    SERVICE_KEEP_AWAKE: frozenset({"duration_minutes", "duration_seconds", "reason"}),
    SERVICE_RELEASE_OWN_LEASE: frozenset({"lease_id"}),
    SERVICE_SET_PROFILE: frozenset({"profile", "ttl_minutes", "reason"}),
    SERVICE_SET_RULE: frozenset({"enabled", "time", "action", "warning_seconds"}),
    SERVICE_SET_MODE_OBSERVE_ONLY: frozenset(),
    SERVICE_REFRESH_STATUS: frozenset(),
    SERVICE_REQUEST_DIAGNOSTICS: frozenset(),
    SERVICE_WAKE_ON_LAN: frozenset({"mac"}),
}


class ProtocolError(ValueError):
    """Error de validación del contrato WEM."""


@dataclass(frozen=True)
class Topics:
    """Topics versionados de una estación WEM."""

    host_id: str
    discovery_prefix: str = DEFAULT_DISCOVERY_PREFIX

    @property
    def prefix(self) -> str:
        """Prefijo de estado y comandos de la estación."""
        return f"wem/v1/{self.host_id}/"

    @property
    def availability(self) -> str:
        """Topic de disponibilidad del agente."""
        return f"{self.prefix}availability"

    @property
    def state_summary(self) -> str:
        """Topic retained con el resumen de estado."""
        return f"{self.prefix}state/summary"

    @property
    def state_activity(self) -> str:
        """Topic retained con la actividad de la estación."""
        return f"{self.prefix}state/activity"

    @property
    def state_blockers(self) -> str:
        """Topic retained con los bloqueadores activos."""
        return f"{self.prefix}state/blockers"

    @property
    def state_profiles(self) -> str:
        """Topic retained con el estado de perfiles de energía."""
        return f"{self.prefix}state/profiles"

    @property
    def state_metrics(self) -> str:
        """Topic retained con las métricas de la estación."""
        return f"{self.prefix}state/metrics"

    @property
    def state_last_decision(self) -> str:
        """Topic retained con la última decisión de política."""
        return f"{self.prefix}state/last_decision"

    @property
    def state_policy(self) -> str:
        """Topic retained con la política aplicada."""
        return f"{self.prefix}state/policy"

    @property
    def command(self) -> str:
        """Topic de comandos wem.command.v1 (QoS 1, no retained)."""
        return f"{self.prefix}cmd/request"

    @property
    def response(self) -> str:
        """Topic de respuestas wem.response.v1."""
        return f"{self.prefix}cmd/response"

    @property
    def event(self) -> str:
        """Topic de eventos del agente."""
        return f"{self.prefix}event"

    @property
    def discovery(self) -> str:
        """Topic de MQTT Device Discovery del agente."""
        return f"{self.discovery_prefix}/device/wem_{self.host_id}/config"


def validate_host_id(value: Any) -> str:
    """Valida y normaliza un host_id con el mismo formato que wem-agent."""
    if not isinstance(value, str):
        raise ProtocolError("host_id debe ser texto")
    cleaned = value.strip()
    if not HOST_ID_RE.fullmatch(cleaned):
        raise ProtocolError(
            "host_id inválido: usa [a-z0-9_-], máximo 48 caracteres, "
            "en minúsculas y sin empezar por - o _"
        )
    return cleaned


def normalize_mac(value: Any) -> str:
    """Valida una MAC de Wake-on-LAN y la devuelve como AA:BB:CC:DD:EE:FF."""
    if not isinstance(value, str):
        raise ProtocolError("la MAC debe ser texto")
    text = value.strip()
    if MAC_HEX_RE.fullmatch(text):
        hex_value = text
    elif MAC_SEPARATED_RE.fullmatch(text):
        hex_value = text.replace(":", "").replace("-", "").replace(".", "")
    else:
        raise ProtocolError(
            "MAC inválida: usa 12 dígitos hexadecimales, por ejemplo aa:bb:cc:dd:ee:ff"
        )
    return ":".join(hex_value[i : i + 2] for i in range(0, 12, 2)).upper()


def build_topics(
    host_id: Any, discovery_prefix: Any = DEFAULT_DISCOVERY_PREFIX
) -> Topics:
    """Construye y valida los topics de una estación."""
    cleaned_host = validate_host_id(host_id)
    if discovery_prefix is None:
        prefix = DEFAULT_DISCOVERY_PREFIX
    elif not isinstance(discovery_prefix, str):
        raise ProtocolError("discovery_prefix debe ser texto")
    else:
        prefix = discovery_prefix.strip() or DEFAULT_DISCOVERY_PREFIX
    if not DISCOVERY_PREFIX_RE.fullmatch(prefix):
        raise ProtocolError("discovery_prefix inválido: usa [A-Za-z0-9_-], máximo 64")
    return Topics(host_id=cleaned_host, discovery_prefix=prefix)


def validate_ttl_seconds(value: Any) -> int:
    """Valida el TTL de un comando (1..120 s por defecto del agente)."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ProtocolError("ttl_seconds debe ser un entero")
    if not MIN_TTL_SECONDS <= value <= MAX_TTL_SECONDS:
        raise ProtocolError(
            f"ttl_seconds fuera de rango: usa entre {MIN_TTL_SECONDS} y {MAX_TTL_SECONDS} s"
        )
    return value


def validate_option_ttl_seconds(value: Any) -> int:
    """Valida el TTL configurable de la integración (5..120 s)."""
    if isinstance(value, bool) or not isinstance(value, int):
        raise ProtocolError("command_ttl_seconds debe ser un entero")
    if not MIN_OPTION_TTL_SECONDS <= value <= MAX_OPTION_TTL_SECONDS:
        raise ProtocolError(
            "command_ttl_seconds fuera de rango: usa entre "
            f"{MIN_OPTION_TTL_SECONDS} y {MAX_OPTION_TTL_SECONDS} s"
        )
    return value


def _require_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ProtocolError(f"{name} debe ser un entero")
    return value


def _validate_reason(value: Any) -> str:
    if not isinstance(value, str):
        raise ProtocolError("reason debe ser texto")
    if len(value) > MAX_REASON_CHARS:
        raise ProtocolError(
            f"reason demasiado largo: máximo {MAX_REASON_CHARS} caracteres"
        )
    return value


def _validate_lease_id(value: Any) -> str:
    if not isinstance(value, str):
        raise ProtocolError("lease_id debe ser texto")
    if len(value) > MAX_LEASE_ID_CHARS:
        raise ProtocolError(
            f"lease_id demasiado largo: máximo {MAX_LEASE_ID_CHARS} caracteres"
        )
    return value


def _validate_profile(value: Any) -> str:
    if not isinstance(value, str):
        raise ProtocolError("profile debe ser texto")
    if len(value) > MAX_PROFILE_CHARS:
        raise ProtocolError(
            f"profile demasiado largo: máximo {MAX_PROFILE_CHARS} caracteres"
        )
    cleaned = value.strip()
    if not cleaned:
        raise ProtocolError("profile es obligatorio")
    if cleaned not in PROFILE_OPTIONS:
        raise ProtocolError("profile inválido: usa " + ", ".join(PROFILE_OPTIONS))
    return cleaned


def validate_params(action: Any, params: Any = None) -> dict[str, Any]:
    """Valida los parámetros exactos que acepta wem-agent para una acción."""
    if not isinstance(action, str) or action not in ALLOWED_ACTIONS:
        raise ProtocolError(f"acción no permitida: {action!r}")
    if params is None:
        raw: Mapping[str, Any] = {}
    elif isinstance(params, Mapping):
        raw = params
    else:
        raise ProtocolError("params debe ser un objeto")

    allowed = ALLOWED_PARAMS[action]
    for key in raw:
        if not isinstance(key, str) or key not in PARAM_KEYS:
            raise ProtocolError(f"parámetro desconocido: {key!r}")
        if key not in allowed:
            raise ProtocolError(f"parámetro no aplicable a {action}: {key}")

    normalized: dict[str, Any] = {}
    for key, value in raw.items():
        if key == "reason":
            normalized[key] = _validate_reason(value)
        elif key == "lease_id":
            normalized[key] = _validate_lease_id(value)
        elif key == "profile":
            normalized[key] = _validate_profile(value)
        elif key == "ttl_minutes":
            ttl = _require_int(value, key)
            if ttl not in ALLOWED_PROFILE_TTL_MINUTES:
                raise ProtocolError("ttl_minutes inválido: usa 30, 60, 120 o 240")
            normalized[key] = ttl
        elif key == "time":
            if not isinstance(value, str):
                raise ProtocolError("time debe ser texto HH:MM")
            if len(value) > MAX_TIME_CHARS:
                raise ProtocolError("time demasiado largo")
            if not TIME_RE.fullmatch(value):
                raise ProtocolError("time inválido: usa HH:MM en formato 24 h")
            normalized[key] = value
        elif key == "action":
            if not isinstance(value, str):
                raise ProtocolError("action debe ser texto")
            if len(value) > MAX_RULE_ACTION_CHARS:
                raise ProtocolError("action demasiado larga")
            if value not in RULE_ACTIONS:
                raise ProtocolError("action inválida: usa " + ", ".join(RULE_ACTIONS))
            normalized[key] = value
        elif key == "delay_seconds":
            delay = _require_int(value, key)
            if not 0 <= delay <= MAX_DELAY_SECONDS:
                raise ProtocolError(
                    f"delay_seconds fuera de rango: 0..{MAX_DELAY_SECONDS}"
                )
            normalized[key] = delay
        elif key == "warning_seconds":
            warning = _require_int(value, key)
            if warning < 0:
                raise ProtocolError("warning_seconds fuera de rango")
            normalized[key] = warning
        elif key == "duration_seconds":
            duration = _require_int(value, key)
            if not 0 <= duration <= MAX_KEEP_AWAKE_SECONDS:
                raise ProtocolError(
                    f"duration_seconds fuera de rango: 0..{MAX_KEEP_AWAKE_SECONDS}"
                )
            normalized[key] = duration
        elif key == "enabled":
            if not isinstance(value, bool):
                raise ProtocolError("enabled debe ser booleano")
            normalized[key] = value
        elif key == "observe_only":
            if not isinstance(value, bool):
                raise ProtocolError("observe_only debe ser booleano")
            normalized[key] = value

    if action in (
        ACTION_SCHEDULE_SUSPEND_WHEN_IDLE,
        ACTION_SCHEDULE_POWER_OFF_WHEN_IDLE,
    ):
        warning = normalized.get("warning_seconds")
        if warning is not None and warning > MAX_SCHEDULE_WARNING_SECONDS:
            raise ProtocolError(
                f"warning_seconds fuera de rango: 0..{MAX_SCHEDULE_WARNING_SECONDS}"
            )
    elif action == ACTION_SET_RULE:
        if "enabled" not in normalized:
            raise ProtocolError("enabled es obligatorio")
        warning = normalized.get("warning_seconds")
        if warning is not None and warning > MAX_RULE_WARNING_SECONDS:
            raise ProtocolError(
                f"warning_seconds fuera de rango: 0..{MAX_RULE_WARNING_SECONDS}"
            )
        if (
            normalized.get("action") == "suspend_force"
            and warning is not None
            and warning < MIN_FORCE_WARNING_SECONDS
        ):
            raise ProtocolError(
                f"warning_seconds mínimo {MIN_FORCE_WARNING_SECONDS} para suspend_force"
            )
    elif action == ACTION_SET_PROFILE:
        if "profile" not in normalized:
            raise ProtocolError("profile es obligatorio")
    elif action == ACTION_SET_MODE:
        if "observe_only" not in normalized:
            raise ProtocolError("observe_only es obligatorio")
        if normalized["observe_only"] is not True:
            raise ProtocolError(
                "observe_only debe ser true; la activación remota no está permitida"
            )

    return normalized


def _as_utc(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def format_timestamp(value: datetime) -> str:
    """Formatea un datetime como RFC3339 en UTC con segundos."""
    return _as_utc(value).strftime("%Y-%m-%dT%H:%M:%SZ")


def _new_request_id(prefix: str = "ha-wem") -> str:
    base = prefix if isinstance(prefix, str) and prefix else "ha-wem"
    candidate = f"{base}-{uuid.uuid4().hex}"
    if not REQUEST_ID_RE.fullmatch(candidate):
        candidate = f"ha-wem-{uuid.uuid4().hex}"
    return candidate


def build_command(
    action: Any,
    params: Any = None,
    *,
    now: datetime | None = None,
    ttl_seconds: Any = DEFAULT_TTL_SECONDS,
    request_id: Any = None,
    id_prefix: str = "ha-wem",
) -> dict[str, Any]:
    """Construye un sobre wem.command.v1 validado y listo para publicar."""
    if not isinstance(action, str) or action not in ALLOWED_ACTIONS:
        raise ProtocolError(f"acción no permitida: {action!r}")
    normalized_params = validate_params(action, params)
    ttl = validate_ttl_seconds(ttl_seconds)

    if now is None:
        current = datetime.now(timezone.utc)
    elif isinstance(now, datetime):
        current = _as_utc(now)
    else:
        raise ProtocolError("now debe ser datetime")
    issued = current.replace(microsecond=0)
    expires = issued + timedelta(seconds=ttl)

    if request_id is None:
        req_id = _new_request_id(id_prefix)
    else:
        if not isinstance(request_id, str):
            raise ProtocolError("request_id debe ser texto")
        req_id = request_id.strip()
        if not REQUEST_ID_RE.fullmatch(req_id):
            raise ProtocolError(
                "request_id inválido: usa [A-Za-z0-9._:-] entre 4 y 64 caracteres"
            )

    return {
        "schema": COMMAND_SCHEMA,
        "request_id": req_id,
        "issued_at": format_timestamp(issued),
        "expires_at": format_timestamp(expires),
        "action": action,
        "params": normalized_params,
    }


def encode_command(command: Mapping[str, Any]) -> str:
    """Serializa un comando como JSON compacto y determinista."""
    if not isinstance(command, Mapping):
        raise ProtocolError("command debe ser un objeto")
    return json.dumps(
        command,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    )


def build_command_json(
    action: Any,
    params: Any = None,
    *,
    now: datetime | None = None,
    ttl_seconds: Any = DEFAULT_TTL_SECONDS,
    request_id: Any = None,
    id_prefix: str = "ha-wem",
) -> str:
    """Construye y serializa un comando wem.command.v1."""
    return encode_command(
        build_command(
            action,
            params,
            now=now,
            ttl_seconds=ttl_seconds,
            request_id=request_id,
            id_prefix=id_prefix,
        )
    )


def _optional_text(data: Mapping[str, Any], key: str) -> str | None:
    value = data.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ProtocolError(f"{key} debe ser texto")
    cleaned = value.strip()
    return cleaned or None


def build_service_command(
    service: Any,
    data: Any = None,
    *,
    now: datetime | None = None,
    ttl_seconds: Any = DEFAULT_TTL_SECONDS,
    request_id: Any = None,
) -> dict[str, Any]:
    """Mapea un servicio HA de WEM a su comando wem.command.v1 exacto."""
    if not isinstance(service, str) or service not in SERVICE_TO_ACTION:
        if service == SERVICE_WAKE_ON_LAN:
            raise ProtocolError("wake_on_lan no publica comandos MQTT")
        raise ProtocolError(f"servicio WEM no soportado: {service!r}")
    if data is None:
        raw: Mapping[str, Any] = {}
    elif isinstance(data, Mapping):
        raw = data
    else:
        raise ProtocolError("datos del servicio inválidos")

    cleaned = {key: value for key, value in raw.items() if key != ATTR_CONFIG_ENTRY_ID}
    allowed_fields = SERVICE_FIELDS[service]
    for key in cleaned:
        if not isinstance(key, str) or key not in allowed_fields:
            raise ProtocolError(f"campo no admitido para {service}: {key!r}")

    action = SERVICE_TO_ACTION[service]
    params: dict[str, Any] = {}

    if service == SERVICE_REQUEST_SUSPEND:
        reason = _optional_text(cleaned, "reason")
        if reason:
            params["reason"] = reason

    elif service == SERVICE_KEEP_AWAKE:
        minutes = cleaned.get("duration_minutes")
        seconds = cleaned.get("duration_seconds")
        if minutes is not None and seconds is not None:
            raise ProtocolError("indica duration_minutes o duration_seconds, no ambos")
        if seconds is not None:
            duration = _require_int(seconds, "duration_seconds")
            if not 1 <= duration <= MAX_KEEP_AWAKE_SECONDS:
                raise ProtocolError(
                    f"duration_seconds fuera de rango: 1..{MAX_KEEP_AWAKE_SECONDS}"
                )
        elif minutes is not None:
            minutes_int = _require_int(minutes, "duration_minutes")
            if not 1 <= minutes_int <= MAX_KEEP_AWAKE_MINUTES:
                raise ProtocolError(
                    f"duration_minutes fuera de rango: 1..{MAX_KEEP_AWAKE_MINUTES}"
                )
            duration = minutes_int * 60
        else:
            duration = 3600
        params["duration_seconds"] = duration
        reason = _optional_text(cleaned, "reason")
        if reason:
            params["reason"] = reason

    elif service == SERVICE_RELEASE_OWN_LEASE:
        lease_id = _optional_text(cleaned, "lease_id")
        if lease_id:
            params["lease_id"] = lease_id

    elif service == SERVICE_SET_PROFILE:
        profile = cleaned.get("profile")
        if not isinstance(profile, str) or not profile.strip():
            raise ProtocolError("profile es obligatorio")
        params["profile"] = profile.strip()
        ttl_minutes = cleaned.get("ttl_minutes")
        if ttl_minutes is not None:
            params["ttl_minutes"] = ttl_minutes
        reason = _optional_text(cleaned, "reason")
        if reason:
            params["reason"] = reason

    elif service == SERVICE_SET_RULE:
        enabled = cleaned.get("enabled")
        if not isinstance(enabled, bool):
            raise ProtocolError("enabled es obligatorio y debe ser booleano")
        params["enabled"] = enabled
        time_value = _optional_text(cleaned, "time")
        if time_value is not None:
            params["time"] = time_value
        action_value = _optional_text(cleaned, "action")
        if action_value is not None:
            params["action"] = action_value
        warning_seconds = cleaned.get("warning_seconds")
        if warning_seconds is not None:
            params["warning_seconds"] = warning_seconds

    elif service == SERVICE_SET_MODE_OBSERVE_ONLY:
        params["observe_only"] = True

    return build_command(
        action,
        params,
        now=now,
        ttl_seconds=ttl_seconds,
        request_id=request_id,
    )


def resolve_entry_settings(data: Any, options: Any = None) -> dict[str, Any]:
    """Combina data/options de una entrada HA con valores por defecto seguros."""
    if not isinstance(data, Mapping):
        raise ProtocolError("la configuración de la entrada no es válida")
    host_id = validate_host_id(data.get("host_id"))
    opts: Mapping[str, Any] = options if isinstance(options, Mapping) else {}

    raw_name = opts.get("name", data.get("name", ""))
    if isinstance(raw_name, str) and raw_name.strip():
        name = raw_name.strip()
    else:
        name = host_id

    raw_mac = opts.get("mac", data.get("mac", ""))
    if raw_mac is None or (isinstance(raw_mac, str) and not raw_mac.strip()):
        mac = ""
    else:
        mac = normalize_mac(raw_mac)

    raw_ttl = opts.get(
        "command_ttl_seconds",
        data.get("command_ttl_seconds", DEFAULT_OPTION_TTL_SECONDS),
    )
    try:
        ttl = validate_option_ttl_seconds(raw_ttl)
    except ProtocolError:
        ttl = DEFAULT_OPTION_TTL_SECONDS

    return {
        "host_id": host_id,
        "name": name,
        "mac": mac,
        "command_ttl_seconds": ttl,
    }
