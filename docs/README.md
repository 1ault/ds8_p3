# Documentación — EV SmartCharge

Documentación del proyecto final de **Desarrollo de Software VIII** (UTP),
escenario 5: microrred y punto de carga para vehículos eléctricos con
Raspberry Pi Pico W.

La estructura sigue la documentación de referencia de
[`ds8_p2`](https://github.com/1ault/ds8_p2): un README que resume, documentos
cortos por tema y un checklist de entrega.

## Mapa de documentos

| Documento | Qué responde |
|---|---|
| [`arquitectura.md`](arquitectura.md) | capas, módulos, FSM, algoritmo de potencia, MQTT, backend y decisiones |
| [`flujo_datos.md`](flujo_datos.md) | recorrido sensor → MQTT → SQLite → panel y comando → ACK |
| [`base_datos.md`](base_datos.md) | tablas, vistas, índices, consultas y cómo inspeccionar el SQLite |
| [`plataforma_nube.md`](plataforma_nube.md) | ThingSpeak: canal de 8 campos y TalkBack |
| [`circuito.md`](circuito.md) | pines, colores, disposición y notas de hardware real |
| [`instalacion.md`](instalacion.md) | backend, Wokwi web, VS Code y solución de problemas |
| [`seguridad.md`](seguridad.md) | auth del panel, TLS del backend, broker privado y alcance de OCPP/OTA |
| [`ocpp_rfid.md`](ocpp_rfid.md) | diseño de OCPP 1.6J, lector MFRC522 y pago simulado con manillas |
| [`guia_demo.md`](guia_demo.md) | guion de sustentación de 8–10 minutos y preguntas del jurado |
| [`entender_el_proyecto.md`](entender_el_proyecto.md) | recorrido completo para alguien que abre el repo por primera vez |
| [`cumplimiento_requisitos.md`](cumplimiento_requisitos.md) | cada requisito del PDF y su evidencia |
| [`checklist.md`](checklist.md) | qué está listo y qué falta antes de entregar |
| [`../docs/latex/informe.pdf`](latex/informe.pdf) | informe técnico completo (44 páginas) |
| [`../firmware/README_WOKWI.md`](../firmware/README_WOKWI.md) | importar el nodo en Wokwi web |
| [`../firmware/README_VSCODE.md`](../firmware/README_VSCODE.md) | extensión de Wokwi y `subir_a_wokwi.bat` |

## Estado actual (importante)

El repositorio tiene **dos layouts de circuito** y hay que unificarlos antes de
entregar:

- **Diseño de referencia** (el del informe y las capturas del 28/11): dos
  breadboards de 830 puntos, 19 partes, 98 conexiones, con relé.
- **Diagrama actual del repo** (`firmware/diagram.json`, commit `960c0f6`):
  dos half breadboards, 18 partes, 51 conexiones, **sin relé**; GP2 va directo
  al LED de salida EV.

Además, el `informe.pdf`, el ZIP de Wokwi y las capturas son del diseño de
referencia, no del diagrama actual. El checklist y la matriz de cumplimiento
marcan estas brechas; no las ocultes en la sustentación.

## Orden de lectura recomendado

1. `README.md` de la raíz (resumen y puesta en marcha).
2. `arquitectura.md` y `flujo_datos.md` (para entender el sistema).
3. `base_datos.md` y `plataforma_nube.md` (persistencia y nube).
4. `circuito.md` (pines y estado del montaje).
5. `cumplimiento_requisitos.md` y `checklist.md` (qué falta).
6. `guia_demo.md` (ensayo de la sustentación).
