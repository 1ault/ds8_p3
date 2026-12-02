# Documentación de EV SmartCharge

Aquí está todo lo que hace falta para entender, ejecutar y defender el
proyecto final de **Desarrollo de Software VIII** (UTP). Elegimos el
escenario 5 del enunciado: una microrred con un punto de carga para
vehículos eléctricos, controlada por una Raspberry Pi Pico W.

La idea es la misma que seguimos en [`ds8_p2`](https://github.com/1ault/ds8_p2):
el README de la raíz cuenta el proyecto a grandes rasgos y cada documento de
esta carpeta profundiza en un tema. No hace falta leerlos todos; elige según
lo que necesites.

## Por dónde empezar

Si es la primera vez que abres el repositorio, empieza por el
[README de la raíz](../README.md) y luego lee
[`entender_el_proyecto.md`](entender_el_proyecto.md), que recorre el sistema
de punta a punta como si lo estuvieras viendo funcionar.

Para entender **cómo está pensado**, sigue con
[`arquitectura.md`](arquitectura.md) y [`flujo_datos.md`](flujo_datos.md).
Ahí se explica por qué hay un backend en medio, cómo decide el nodo cuánta
potencia entregar y qué camino recorre cada dato.

Si lo que quieres es **hacerlo funcionar**, ve directo a
[`instalacion.md`](instalacion.md). Para el lado del hardware está
[`circuito.md`](circuito.md), y para cargar el nodo en el simulador están
[`../firmware/README_WOKWI.md`](../firmware/README_WOKWI.md) (Wokwi en el
navegador) y [`../firmware/README_VSCODE.md`](../firmware/README_VSCODE.md)
(la extensión de VS Code).

Y si estás **preparando la entrega o la sustentación**, te sirven
[`cumplimiento_requisitos.md`](cumplimiento_requisitos.md),
[`checklist.md`](checklist.md) y [`guia_demo.md`](guia_demo.md).

## Todos los documentos

| Documento | De qué trata |
|---|---|
| [`entender_el_proyecto.md`](entender_el_proyecto.md) | el recorrido completo para alguien que llega por primera vez |
| [`arquitectura.md`](arquitectura.md) | las capas del sistema, los módulos, la máquina de estados, el cálculo de potencia y las decisiones de diseño |
| [`flujo_datos.md`](flujo_datos.md) | el viaje de una lectura hasta el panel y el de un comando hasta su confirmación |
| [`protocolos.md`](protocolos.md) | el mapa de los protocolos (I²C, SPI, MQTT, TLS, HMAC, HTTP/SSE, ThingSpeak, OCPP): para qué sirve cada uno y dónde se explica a fondo |
| [`base_datos.md`](base_datos.md) | las tablas de SQLite, sus vistas y las consultas de históricos |
| [`plataforma_nube.md`](plataforma_nube.md) | cómo se usa ThingSpeak para el dashboard y para mandar órdenes con TalkBack |
| [`circuito.md`](circuito.md) | cómo está armado el circuito en Wokwi y a qué pin va cada cosa |
| [`lcd_i2c.md`](lcd_i2c.md) | cómo habla el firmware con el LCD por I²C |
| [`format_specifiers.md`](format_specifiers.md) | los `%s`, `%d` y compañía que usa el firmware para armar textos |
| [`firmware/README.md`](firmware/README.md) | el firmware módulo por módulo |
| [`instalacion.md`](instalacion.md) | cómo ponerlo en marcha y qué hacer cuando algo falla |
| [`pruebas.md`](pruebas.md) | qué pruebas hay, cómo correrlas y qué demuestran |
| [`seguridad.md`](seguridad.md) | qué está protegido, qué no y por qué |
| [`ocpp_rfid.md`](ocpp_rfid.md) | el lector RFID, el saldo simulado y el gateway OCPP 1.6J |
| [`cumplimiento_requisitos.md`](cumplimiento_requisitos.md) | cada requisito del enunciado y dónde se cumple |
| [`checklist.md`](checklist.md) | qué está listo y qué falta antes de entregar |
| [`guia_demo.md`](guia_demo.md) | el guion de la sustentación y las preguntas que pueden hacer |
| [`proyecto-final_DS8.pdf`](proyecto-final_DS8.pdf) | el enunciado del curso |
| [`latex/informe.pdf`](latex/informe.pdf) | el informe técnico completo |

## En qué punto estamos

El circuito ya está en su versión casi final: dos *half breadboards*, 20
partes y 62 conexiones, con el relé que hace de contactor y un lector RFID
MFRC522. Es el mismo circuito que tiene el proyecto
[ds8_p3 en Wokwi](https://wokwi.com/projects/481987577531457537).

El lector RFID ya funciona: una manilla conocida inicia la sesión y el
backend descuenta el costo de un saldo prepago simulado. Además, el
backend puede hablar OCPP 1.6J con una CSMS en nombre de la Pico (ver
[`ocpp_rfid.md`](ocpp_rfid.md)). El informe, el ZIP de Wokwi y las capturas
de la simulación (`wokwi_01` a `wokwi_10`) todavía muestran el montaje
anterior y hay que regenerarlos con esta versión.

Un detalle que antes no estaba y ahora sí: los ajustes que se cambian por
comando (`set_mode`, `set_limit` y `demand_response`) se guardan en
`estado.json`, así que sobreviven a un reinicio del nodo.
