# Decisión: panel integrado de la estación

WEM registra **WEM · Estación** (`/wem-estacion`) mediante `panel_custom` de
Home Assistant. Elegimos este mecanismo porque Home Assistant entrega al
componente web el objeto `hass` de la sesión actual. Eso permite leer estados y
llamar acciones existentes sin iframes, credenciales propias ni otro cliente
MQTT. Una estrategia Lovelace necesitaría además un dashboard configurado como
consumidor de la estrategia y el registro de su recurso. La vía de
`panel_custom` mantiene el ciclo de instalación en una sola integración.

Los recursos `panel.mjs`, `model.mjs` y `panel.css` viajan en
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

Las acciones reutilizan servicios `wem.*` y siempre especifican la estación
seleccionada. Cada cambio necesita confirmación. Solo se puede crear una regla
de suspensión normal; una regla forzada ya existente se identifica como tal.
No se permiten cambios del horario mientras el panel conoce una acción
pendiente: el agente puede cancelar pendientes cuando modifica una regla.
El agente sigue decidiendo si una solicitud procede.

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
