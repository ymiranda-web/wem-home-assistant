# Workstation Energy Manager

Integración personalizada de Home Assistant para **Workstation Energy Manager (WEM)**. Añade un panel de estación al menú lateral, configuración desde la interfaz y servicios MQTT hacia `wem-agent`, además de Wake-on-LAN.

- Dominio: `wem`
- Versión del código: `0.3.0` (consulta la versión instalada en el propio panel)
- Home Assistant mínimo: `2026.12.0`
- Distribución: repositorio público para el **Marketplace** de Home Assistant o instalación manual, con estructura de integración compatible con HACS
- Sin secretos, MACs reales, IPs privadas ni credenciales del broker en el repositorio

[![Abrir en el Marketplace de tu Home Assistant](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=ymiranda-web&repository=wem-home-assistant&category=integration)

## Alcance

El agente `wem-agent` sigue siendo la autoridad final: decide y ejecuta la suspensión o el apagado según su política, bloqueadores y gates opt-in. Esta integración:

- configura la estación en Home Assistant mediante `host_id`, nombre visible y MAC opcional;
- guarda la MAC de Wake-on-LAN solo en la entrada de Home Assistant;
- registra servicios que construyen y publican comandos MQTT validados (QoS 1, `retain=false`, `request_id` único, timestamps RFC3339 en UTC y TTL corto configurable);
- ofrece Wake-on-LAN llamando a `wake_on_lan.send_magic_packet`, sin depender de que el agente esté en línea;
- muestra estado, próximas acciones, protecciones, energía y versiones en **WEM · Estación**;
- **no crea entidades propias**: las entidades de la estación las sigue publicando `wem-agent` mediante MQTT Discovery en `homeassistant/device/wem_<host_id>/config`, evitando duplicados;
- no usa shell, no guarda credenciales MQTT del broker y no permite activar remotamente la actuación.

El agente empieza en `observe_only=true` y los gates de actuación están desactivados por defecto. Hasta que se habiliten de forma local y explícita, los comandos de suspensión o apagado se rechazan de forma segura y la regla solo registra la decisión simulada.

## Requisitos

1. Home Assistant `2026.12.0` o superior.
2. La integración **MQTT** de Home Assistant configurada y cargada. La integración WEM usa la conexión MQTT de Home Assistant; no pide host, usuario, contraseña ni certificados del broker. Si MQTT no está cargado, el flujo de configuración aborta con `mqtt_not_configured`.
3. `wem-agent` con `mqtt.enabled=true` y un `mqtt.host_id` estable con el formato `[a-z0-9][a-z0-9_-]{0,47}` (máximo 48 caracteres, minúsculas, sin empezar por `-` ni `_`). El mismo `host_id` se usa en los topics `wem/v1/<host_id>/...` y en el discovery `homeassistant/device/wem_<host_id>/config`.
4. Para Wake-on-LAN, conectividad L2/broadcast entre Home Assistant y la estación. WEM carga la dependencia nativa `wake_on_lan`. Introduce la MAC en las opciones de la entrada.
5. Opcional pero recomendado: ACL de Mosquitto que restrinja al usuario del agente a su prefijo y al discovery, y al usuario MQTT de Home Assistant a publicar comandos en `wem/v1/<host_id>/cmd/request`. Ver [Seguridad y ACL](#seguridad-y-acl).

## Instalación

### Marketplace de Home Assistant (2026.11+)

Desde Home Assistant **2026.11**, el **Marketplace** viene integrado en Core en **Ajustes → Marketplace** y sustituye a HACS. No hace falta instalar HACS; si vienes de HACS, su contenido migra automáticamente.

1. Abre **Ajustes → Marketplace**.
2. Pulsa **Añadir desde enlace** (o usa el badge de arriba, que abre este repositorio directamente en el Marketplace de tu instancia).
3. Si el Marketplace pide conectar tu cuenta de GitHub, concédelo: solo lee información pública y es necesario para añadir repositorios personalizados. Acepta también el aviso de primera ejecución si aún no lo has hecho.
4. Introduce `ymiranda-web/wem-home-assistant` o la URL `https://github.com/ymiranda-web/wem-home-assistant`, selecciona el tipo **Integración** y pulsa **Añadir**.
5. Abre **Workstation Energy Manager** en la lista y pulsa **Instalar**. El Marketplace instala una versión publicada; la primera que incluye el panel es `v0.2.0`.
6. Reinicia Home Assistant cuando el Marketplace lo indique para cargar la integración.
7. Ve a **Ajustes → Dispositivos y servicios → Añadir integración** y elige **Workstation Energy Manager**.

El repositorio es un repositorio **personalizado**: no aparece en el catálogo público del Marketplace salvo que se proponga y apruebe en `hacs/default`. Mientras tanto funciona igual añadiéndolo desde el enlace.

#### Formato HACS

El repositorio conserva `hacs.json` y `custom_components/wem/` para su instalación como repositorio personalizado de tipo **Integración**. El mínimo declarado sigue siendo Home Assistant `2026.12.0`, donde corresponde usar el Marketplace integrado.

### Instalación manual

1. Descarga una release o clona el repositorio.
2. Copia la carpeta completa `custom_components/wem` dentro de `<config>/custom_components/wem` de Home Assistant, incluyendo `panel_assets/`.
3. Reinicia Home Assistant.
4. Ve a **Ajustes → Dispositivos y servicios → Añadir integración** y elige **Workstation Energy Manager**.

La integración no tiene dependencias Python externas que instalar (`requirements: []`).

## Panel WEM · Estación

Tras instalar o actualizar y reiniciar, abre **WEM · Estación** en el menú lateral
(`/wem-estacion`) con una cuenta administradora de Home Assistant.
Si configuras varias estaciones, aparece un selector. No necesitas pegar YAML,
crear un dashboard ni registrar archivos en Lovelace.

- **Cabecera**: estado, modo, próxima acción y cuenta regresiva en vivo. Si el agente solo informa el horario diario, el panel estima la próxima hora en la zona de la estación (o de Home Assistant).
- **Acciones**: **Encender** por red y **Suspender ahora** aparecen arriba y piden confirmación. WEM comprueba las protecciones al suspender y la respuesta del agente indica el motivo del rechazo. El apagado inmediato solo aparece si el agente lo habilita y publica su botón MQTT.
- **Energía**: elige Automático, Ahorro, Equilibrado o Rendimiento. El panel distingue el perfil solicitado del efectivo.
- **Planificador**: configura una regla diaria para suspender, suspender de forma forzada o apagar, según lo que permita la estación. Guardar o desactivar pide confirmación; el aviso del planificador es de 10 minutos, o 30 para la opción forzada.
- **Protecciones e historial**: muestra los bloqueos y hasta 24 cambios recientes del historial de Home Assistant. La potencia disponible es una estimación de CPU, no del enchufe.
- **Versiones instaladas**: muestra el componente HA desde `manifest.json` y lo informado por el agente. Con agentes anteriores, muestra su versión si existe `sensor.wem_agent_version` y marca los demás datos como no informados.

Si ya tienes el panel YAML del repositorio WEM, seguirá accesible con su nombre y
URL anteriores. Puedes usar directamente el panel nuevo. Las automatizaciones,
scripts y helpers de avisos existentes se conservan: sus notificaciones dependen
de esa instalación opcional. Si el horario anterior está instalado y apunta a
esa estación, el panel sincroniza sus tres ayudantes para conservar el mismo
horario tras reiniciar Home Assistant.
Si la automatización anterior sigue activa con ayudantes declarados en YAML, el
panel rechaza el guardado: un valor `initial` puede sustituir el nuevo horario al
arrancar. Puedes desactivar esa automatización desde la interfaz y dejar el
planificador a cargo de WEM.
Véase la [decisión técnica](docs/panel.md).

## Configuración

### Flujo de configuración

En **Añadir integración → Workstation Energy Manager** se solicitan:

| Campo | Obligatorio | Descripción |
| --- | --- | --- |
| `host_id` | Sí | Debe coincidir con `mqtt.host_id` de `wem-agent`. Formato `[a-z0-9][a-z0-9_-]{0,47}`: minúsculas, máximo 48 caracteres, sin empezar por `-` o `_`. Se usa como `unique_id`; un `host_id` duplicado aborta el flujo. |
| Nombre visible | No | Nombre amigable de la entrada. Si se omite, se usa el `host_id`. |
| MAC de Wake-on-LAN | No | MAC Ethernet opcional. Se valida y normaliza a `AA:BB:CC:DD:EE:FF`. Se guarda solo en la entrada/opciones de Home Assistant, nunca en este repositorio. |

El flujo comprueba que la integración MQTT de Home Assistant esté cargada antes de mostrar el formulario y no solicita credenciales del broker.

### Opciones

En la entrada de la integración, **Configurar** abre el flujo de opciones para actualizar:

- **Nombre visible**: si se deja vacío, vuelve a `host_id`.
- **MAC de Wake-on-LAN**: admite formatos con `:`, `-`, `.` o 12 dígitos hexadecimales; se normaliza a mayúsculas con `:`. Se puede vaciar para quitar Wake-on-LAN.
- **TTL de comandos (segundos)**: entre `5` y `120`; por defecto `30`. `wem-agent` rechaza TTL superiores a su `mqtt.command_max_ttl_seconds` (120 s por defecto).

La configuración se guarda en la entrada de Home Assistant (`data` para `host_id`; `options` para nombre, MAC y TTL). No se escribe nada en el repositorio ni en el broker.

## Topics y protocolo

Topics usados por la integración:

| Uso | Topic |
| --- | --- |
| Comandos | `wem/v1/<host_id>/cmd/request` |
| Respuestas del agente | `wem/v1/<host_id>/cmd/response` |
| Discovery del agente | `homeassistant/device/wem_<host_id>/config` |

Cada comando se publica con:

- `schema`: `wem.command.v1`
- `request_id`: `ha-wem-<32 hex>` aleatorio único (cumple `[A-Za-z0-9._:-]{4,64}`)
- `issued_at`: UTC RFC3339, por ejemplo `2026-01-02T03:04:05Z`
- `expires_at`: `issued_at + TTL` (30 s por defecto, configurable entre 5 y 120 s)
- `action`: una de las acciones permitidas por `wem-agent`
- `params`: objeto con las claves exactas que acepta el agente para esa acción (nunca campos desconocidos)

Publicación: **QoS 1**, **retain false**, JSON compacto y determinista. La integración no ejecuta comandos de shell ni interpreta respuestas como órdenes; las respuestas `wem.response.v1` las publica el agente en `cmd/response`.

## Servicios

Todos los servicios se registran una vez y se eliminan al descargar la última entrada cargada. Aceptan el campo opcional `config_entry_id` para elegir la entrada cuando hay varias cargadas; si solo hay una, se selecciona automáticamente.

| Servicio | Acción `wem.command.v1` | Campos del servicio | `params` enviados al agente |
| --- | --- | --- | --- |
| `wem.cancel_pending_suspend` | `cancel_pending_suspend` | Sin campos propios | `{}` |
| `wem.request_suspend` | `request_suspend` | `reason` opcional | `{reason?}`; el agente aplica su cuenta atrás de aviso y sus comprobaciones de seguridad |
| `wem.keep_awake` | `keep_awake` | `duration_minutes` o `duration_seconds` (no ambos; por defecto 60 min) y `reason` opcional | `{"duration_seconds": n, "reason"?: "..."}`; minutos se convierten a segundos (1..86400 s) |
| `wem.release_own_lease` | `release_own_lease` | `lease_id` opcional | `{lease_id?}`; solo libera leases propiedad de MQTT, omite `lease_id` para liberar todos los de MQTT |
| `wem.set_profile` | `set_profile` | `profile` obligatorio (`auto`, `power-saver`, `balanced`, `performance`), `ttl_minutes` opcional (`30`, `60`, `120`, `240`) y `reason` opcional | `{"profile": "...", "ttl_minutes"?: n, "reason"?: "..."}` |
| `wem.set_rule` | `set_rule` | `enabled` obligatorio; `time` (`HH:MM`), `action` (`suspend`, `poweroff`, `suspend_force`), `warning_seconds` (0..7200) y `sync_legacy_helpers` opcionales | `{"enabled": bool, "time"?: "HH:MM", "action"?: "...", "warning_seconds"?: n}`; para `suspend_force`, `warning_seconds` mínimo 1800 |
| `wem.set_mode_observe_only` | `set_mode` | Sin campos propios | `{"observe_only": true}`; solo rollback, nunca activa actuación remota |
| `wem.refresh_status` | `refresh_status` | Sin campos propios | `{}` |
| `wem.request_diagnostics` | `request_diagnostics` | Sin campos propios | `{}` |
| `wem.wake_on_lan` | No publica MQTT | `mac` opcional | No aplica: llama a `wake_on_lan.send_magic_packet` con la MAC normalizada; si se omite `mac`, usa la MAC guardada en las opciones de la entrada. Funciona con el agente desconectado. |

Notas del contrato:

- `wem.release_own_lease` no envía `reason` porque `wem-agent` lo rechaza para esa acción.
- `wem.keep_awake` no envía `duration_minutes`: lo convierte a `duration_seconds`, que es el único campo de duración que acepta el agente.
- `wem.set_mode_observe_only` no acepta `observe_only=false`; la activación remota de actuación está prohibida en el agente.
- `wem.set_rule` omite los campos no indicados para conservar el valor actual de la regla en el agente.
- `sync_legacy_helpers` es una opción local que utiliza el panel para `wem.set_rule`. Requiere permisos de administrador, hora, acción y aviso explícitos; el campo no se envía al agente.
- `wem.request_suspend`, `wem.set_profile` y `wem.set_rule` admiten respuesta opcional: con respuesta solicitada, se espera a que `wem-agent` acepte, aplique o rechace el comando. Sin respuesta solicitada, las llamadas anteriores siguen publicando por MQTT como antes.
- No se exponen servicios para `request_poweroff`, `schedule_suspend_when_idle` ni `schedule_poweroff_when_idle` para mantener un alcance seguro. Las entidades de botón que publique `wem-agent` por MQTT Discovery siguen existiendo si el agente las publica.
- Cualquier campo no admitido, acción desconocida, parámetro fuera de rango, `host_id` inválido, MAC inválida o TTL fuera de rango se rechaza antes de publicar en MQTT.

### Ejemplos

```yaml
# Mantener la estación despierta 45 minutos
action: wem.keep_awake
data:
  duration_minutes: 45
  reason: "compilación nocturna"

# Cancelar una suspensión pendiente
action: wem.cancel_pending_suspend

# Programar la regla diaria (suspensión normal con 10 minutos de aviso)
action: wem.set_rule
data:
  enabled: true
  time: "23:30"
  action: suspend
  warning_seconds: 600

# Volver inmediatamente a modo solo observación
action: wem.set_mode_observe_only

# Encender por Wake-on-LAN usando la MAC guardada en las opciones
action: wem.wake_on_lan
```

## MQTT Discovery y entidades

Esta integración no define entidades propias ni reclama `unique_id` de entidades. `wem-agent` publica el dispositivo `wem_<host_id>` y sus entidades (`sensor.*`, `binary_sensor.*`, `select.*`, `button.*`) mediante MQTT Device Discovery en el prefijo configurado en el agente (`homeassistant` por defecto). La integración aporta la configuración en UI y los servicios; el discovery del agente aporta las entidades. No crees entidades MQTT manuales con los mismos `unique_id`.

## Seguridad y ACL

- Sin secretos en Git: no se incluyen credenciales del broker, tokens, claves, MACs reales, IPs privadas ni rutas locales. La MAC solo se guarda en la entrada de Home Assistant.
- La integración no pide ni almacena credenciales MQTT; usa la integración MQTT de Home Assistant.
- Los comandos no son retained, llevan TTL corto, `request_id` único y solo se publican en `wem/v1/<host_id>/cmd/request` con QoS 1.
- `wem-agent` valida schema, timestamps, TTL máximo, tamaño, deduplicación, acción permitida y parámetros exactos; rechaza comandos retained, expirados, con campos desconocidos o fuera de rango y responde en `cmd/response`.
- El agente es la autoridad final: `observe_only=true` por defecto, gates de actuación opt-in y bloqueadores (OpenCode, SSH, Docker, VMs, inhibidores de logind) siempre prevalecen sobre las solicitudes.
- `set_mode` solo permite rollback a `observe_only=true`; no existe activación remota de la actuación.
- No se usa shell ni interpolar cadenas en comandos del sistema.
- Wake-on-LAN usa magic packets no autenticados; úsalo solo en una red local de confianza. El servicio se ejecuta en el host de Home Assistant, no en el agente dormido.

ACL recomendada en Mosquitto (ejemplo con placeholders, sin secretos). Ajusta los nombres de usuario a los de tu broker:

```text
# Usuario MQTT exclusivo de wem-agent
user wem_agent
topic readwrite wem/v1/<host_id>/#
topic write homeassistant/device/wem_<host_id>/config

# Usuario MQTT de la integración MQTT de Home Assistant
user home_assistant
topic readwrite wem/v1/<host_id>/#
topic read homeassistant/device/wem_<host_id>/config
```

Recomendaciones adicionales: deshabilitar acceso anónimo, usar credenciales únicas y ACL por usuario, no exponer el broker fuera de la red local y valorar TLS si el medio no es confiable. Cualquier cambio en el broker, Home Assistant o el agente debe hacerse con backup, aprobación explícita y rollback; esta integración no modifica esas configuraciones.

## Limitaciones

- No crea entidades ni se suscribe a topics de estado: el panel usa las entidades del MQTT Discovery de `wem-agent` asociadas a cada estación.
- No implementa servicios para `request_poweroff` ni para las acciones `schedule_*`.
- El historial depende de que Home Assistant tenga registros para las entidades WEM. El panel no almacena histórico propio.
- Requiere la integración MQTT de Home Assistant cargada y el servicio `wake_on_lan.send_magic_packet` disponible para Wake-on-LAN.
- El `host_id` es fijo por entrada; para cambiarlo se elimina la entrada y se crea otra.

## Desarrollo y pruebas

Las pruebas usan solo la biblioteca estándar de Python (`unittest`), sin instalar Home Assistant ni dependencias externas, y no acceden a la red ni envían Wake-on-LAN:

```bash
python3 -m unittest discover -s tests -v
python3 -m compileall custom_components tests
node --check custom_components/wem/panel_assets/panel.mjs
node --check custom_components/wem/panel_assets/model.mjs
node --check custom_components/wem/panel_assets/schedule.mjs
node --check custom_components/wem/panel_assets/history.mjs
node --test tests/panel.test.mjs
```

`tests/panel-browser.html` comprueba los controles con una sesión simulada; se
puede abrir desde un servidor HTTP local que sirva la raíz del repositorio.

La lógica del protocolo (`custom_components/wem/protocol.py`) es pura y testeable: validación de `host_id`, normalización de MAC, topics, construcción del sobre `wem.command.v1`, TTL, `request_id` único, mapeo de servicios a parámetros exactos y JSON determinista. Las pruebas también validan `hacs.json`, `manifest.json`, `services.yaml`, `strings.json`, `translations/es.json`, `translations/en.json` y que no haya secretos, IPs privadas, MACs reales ni rutas privadas en el repositorio.

## Licencia

MIT. Ver [LICENSE](LICENSE).
