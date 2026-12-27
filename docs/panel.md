# Decisión: panel integrado de la estación

WEM registra **WEM · Estación** (`/wem-estacion`) mediante `panel_custom` de
Home Assistant. Elegimos este mecanismo porque Home Assistant entrega al
componente web el objeto `hass` de la sesión actual. Eso permite leer estados y
llamar acciones existentes sin iframes, credenciales propias ni otro cliente
MQTT. Una estrategia Lovelace necesitaría además un dashboard configurado como
consumidor de la estrategia y el registro de su recurso. La vía de
`panel_custom` mantiene el ciclo de instalación en una sola integración.

Los módulos y estilos del panel viajan en
`custom_components/wem/panel_assets/`. Home Assistant sirve solo esos archivos;
no contienen datos de estación. No hay compilación, CDN, tarjetas comunitarias
ni configuración manual. El módulo raíz lleva la versión del manifest en la URL
y las rutas estáticas no usan caché de larga duración. El panel aislado respeta
las variables de tema de Home Assistant, usa sus iconos y menú lateral nativos y
trae sus textos en español.

La consulta de metadatos `wem/panel_info` y el panel requieren una cuenta
administradora. Los metadatos entregan nombre, entrada y disponibilidad de
Wake-on-LAN, nunca la MAC. Cada fila del registro de entidades se resuelve dentro
del dispositivo MQTT `wem_<host_id>` por su ID único: renombrar un `entity_id`
o añadir otra estación no desvía las lecturas ni los controles. El dispositivo
y las entidades MQTT siguen perteneciendo al discovery del agente.

Las acciones usan la estación seleccionada. **Encender** y **Suspender ahora**
están en la cabecera; el apagado inmediato, cuando está permitido, usa el
botón MQTT de esa estación. Encendido, suspensión, apagado y cambios del
planificador requieren confirmación. Wake-on-LAN sigue disponible si el agente
está desconectado: toma la MAC de la entrada o del ayudante anterior si
`input_text.wem_host_id` coincide con la estación.

`wem.request_suspend`, `wem.set_profile` y `wem.set_rule` admiten respuesta opcional.
El panel la solicita y Core se suscribe al topic de la estación antes de publicar.
El `request_id` permite presentar el motivo real del rechazo sin confundirlo con
otra operación; «aceptada» no significa que la suspensión ya ocurrió. La cuenta
atrás prioriza el instante del pendiente con su offset. Si solo hay una hora
diaria, estima la siguiente ocurrencia en la zona informada por la estación o,
en su ausencia, en la zona de HA. En una hora omitida o repetida por un cambio
de horario espera a que el agente indique un instante exacto. El historial usa
la API de History de HA y depende de las entidades registradas por Recorder.

## Coherencia con el planificador anterior

El panel ofrece las acciones que habilita la estación, y no cambia una regla
si conoce una acción pendiente porque el agente puede cancelarla al editar.
Guarda `enabled`, `time`, `action` y `warning_seconds` juntos. Usa 600 segundos
para suspender o apagar y 1800 para suspensión forzada: son también los valores
que la automatización anterior deriva de la acción, incluso al arrancar HA.

La opción local `sync_legacy_helpers` afecta solo a la estación identificada
por `input_text.wem_host_id`. Si existen los ayudantes anteriores, Core pausa
la automatización `wem_apply_schedule_rule` por ID de registro, si estaba activa
(también reconoce la entidad anterior si referencia los tres ayudantes),
actualiza hora, acción y activación a través de los servicios de HA y publica
**una sola** regla al agente. Después restablece el estado anterior de la
automatización. Si el agente rechaza el cambio o no lo confirma, restablece los
ayudantes antes de habilitarla; ante falta de confirmación conviene comprobar la
regla publicada por el agente, porque un acuse perdido no prueba que no se aplicó.
Si falla la restauración de algún ayudante, la automatización queda pausada
para no reaplicar valores parciales. Sin ayudantes, el panel llama al agente
directamente. Una configuración heredada incompleta se indica como error.

Con la automatización anterior activa, un ayudante declarado en YAML puede
tener `initial`, que Home Assistant aplica antes que el estado guardado; la
automatización enviaría esos valores al agente al arrancar. Como `initial` no
es visible en los atributos, el panel rechaza el cambio si HA marca alguno de
esos ayudantes como «no editable». Con ayudantes gestionados desde la interfaz,
o con la automatización anterior desactivada, el guardado sigue disponible.

## Contrato de versiones

`sensor.wem_versions` es el ID **por defecto** del sensor de diagnóstico MQTT
`wem_<host_id>_versions`. Su estado es la versión del agente. Sus atributos
provienen de `versions` en `state/summary`: `agent`, `package`, `gui`, `desktop`,
`session`, `wemctl`, `mismatch` (booleano), `outdated` (lista de componentes),
`updated_at` (RFC 3339) y `components` (detalle por componente). El discovery
anuncia además `dev.sw`, abreviatura MQTT de `device.sw_version`. El panel usa
las versiones informadas por el agente y no las compara con la numeración del
componente HA. Sin el sensor nuevo, `sensor.wem_agent_version` aporta el único
dato confirmado desde la estación.

## Texto para la guía de despliegue de WEM

> Para ver y controlar la estación en Home Assistant, instala
> [Workstation Energy Manager para Home Assistant](https://github.com/ymiranda-web/wem-home-assistant)
> (versión del componente `0.2.0` o superior). Tras reiniciar y añadir la
> integración con el mismo `mqtt.host_id` del agente, abre **WEM · Estación** en
> el menú lateral con una cuenta administradora. El panel echa a andar sin
> importar `dashboard.yaml` ni registrar recursos de Lovelace. El dashboard YAML
> es una opción heredada. Conserva `automations.yaml`, `helpers.yaml` y
> `scripts.yaml` si ya los usas para avisos, acciones desde notificaciones o el
> horario anterior. Comprueba **Versiones instaladas** para ver las versiones
> informadas por el agente y la versión local del componente HA.
