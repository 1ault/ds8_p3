# Las pruebas

Este documento cuenta qué pruebas automáticas tiene el proyecto, cómo
correrlas y, sobre todo, qué demuestra cada una. También incluye una idea de
cómo enseñarlas en la sustentación.

## Dónde están y qué cubren

Todas viven en la carpeta [`tests/`](../tests/) y son 94:

- [`test_microgrid.py`](../tests/test_microgrid.py) prueba la lógica de la
  microrred: cómo se convierten las lecturas a kW, el cálculo de potencia,
  los modos, la reducción por temperatura, los estados del cargador, las
  sesiones y que los ajustes se guarden bien.
- [`test_mqtt_y_backend.py`](../tests/test_mqtt_y_backend.py) prueba la parte
  de comunicación y servidor: que los paquetes MQTT se armen y se lean bien,
  que SQLite no duplique lecturas, que los comandos se cierren con su
  respuesta y que los datos de ThingSpeak salgan en los campos correctos.
- [`test_rfid.py`](../tests/test_rfid.py) prueba el lector de manillas y el
  saldo simulado: el formato del UID, qué manilla puede cargar, la recarga,
  el cobro, la migración de la base, que una presentación abra una sola
  sesión y el historial de pagos por manilla (en la base, la API y la CLI).
- [`test_ocpp.py`](../tests/test_ocpp.py) prueba el gateway OCPP 1.6J: cómo
  se traducen los eventos a mensajes OCPP, que cada mensaje tenga un id
  único, el timeout, la cola cuando no hay conexión, que no haya dos start o
  dos stop, y una prueba de integración con la CSMS de demo de verdad,
  conectada por WebSocket, que incluye la reconexión.
- [`test_panel_login.py`](../tests/test_panel_login.py) prueba el login del
  panel: la cookie firmada, que la API ya no abra la ventana del navegador y
  que `curl` pueda seguir entrando con usuario y clave.
- [`test_seguridad_iot.py`](../tests/test_seguridad_iot.py) cruza el backend
  con la Pico: el backend firma un comando y la Pico lo verifica de verdad.
  Prueba que un comando alterado, sin firma, para otro nodo, vencido o
  repetido no se ejecute, que sin clave nadie mande ni obedezca, y que el
  TLS de la Pico exija la CA correcta.
- [`test_billetera.py`](../tests/test_billetera.py) prueba el cobro sin
  internet: que la lista que firma el backend la acepte la Pico, que una
  lista falsa, vieja o de otro nodo no se aplique, que un cobro offline
  quede pendiente y se borre cuando el backend lo confirma, que la
  billetera sobreviva a un reinicio, que la Pico corte cuando se acaba el
  saldo y que el backend no cobre dos veces el mismo pago.
- [`test_modo_hibrido.py`](../tests/test_modo_hibrido.py) prueba el broker
  local y el modo híbrido con el cliente MQTT **del firmware** y TLS de
  verdad: que la Pico publique y el backend reciba, los retenidos, el
  testamento, que un broker con un certificado de otra CA se rechace, que
  el eco de la copia a HiveMQ se descarte y que la Pico pase a HiveMQ si el
  local no contesta. Las que usan TLS se saltan si no hay `openssl`.
- [`test_estilo.py`](../tests/test_estilo.py) revisa que no haya docstrings en
  el código (más abajo se explica por qué).
- [`conftest.py`](../tests/conftest.py) no es una prueba: le dice a pytest
  dónde encontrar los módulos del firmware para poder importarlos.

Lo interesante es que **ninguna necesita la Pico**. La lógica de decisión
está en `microgrid.py`, que no toca ningún pin, así que se puede importar y
probar en una computadora normal. El hardware, en cambio, se prueba en Wokwi.

## Cómo se corren

Desde la raíz del proyecto, en la terminal de VS Code:

```powershell
.venv\Scripts\python -m pytest -q
```

Si todo está bien, verás algo así:

```text
94 passed in 9.44s
```

Hay algunas variantes que vienen bien según lo que quieras ver. Con `-v`
aparece el nombre y el resultado de cada prueba; también puedes correr un
solo archivo, una sola prueba, buscar por palabra o simplemente listar las
que existen sin ejecutarlas:

```powershell
.venv\Scripts\python -m pytest -v
.venv\Scripts\python -m pytest tests\test_microgrid.py -v
.venv\Scripts\python -m pytest tests\test_microgrid.py::test_flujo_completo_de_sesion -v
.venv\Scripts\python -m pytest -k "estop or temperatura" -v
.venv\Scripts\python -m pytest --collect-only -q
```

## Qué demuestra cada grupo

### La microrred (13 pruebas)

Estas pruebas responden a la pregunta "¿el cargador decide bien?".
Comprueban que la lectura del ADC se convierta a kW sin salirse de los
límites; que la potencia calculada respete el máximo del cargador, el límite
de la red y el modo eco; que la respuesta a la demanda limite y que el modo
`fast` la ignore; y que la temperatura reduzca la potencia y, si sube
demasiado, dispare una falla.

También recorren una sesión completa, de `AVAILABLE` a `CONNECTED`, a
`CHARGING` y a `PAUSED`, y verifican que el E-STOP, la retirada del auto y
la sobrecarga de la red generen los eventos correctos. Por último, revisan
que el resumen que usa el panel traiga el código de estado y que los ajustes
(`mode`, `grid_limit_kw`, `dr_limit_kw`) se guarden y se recuperen; si alguno
tiene un valor inválido, vuelve al valor por defecto.

### MQTT y backend (10 pruebas)

Estas responden a "¿los datos llegan y se guardan bien?". Revisan cómo se
codifica la longitud variable de los paquetes MQTT, que el `CONNECT` lleve
su *Last Will*, y que un `PUBLISH` con QoS 1 se arme y se lea correctamente.

Del lado del servidor comprueban que reenviar una lectura no la duplique en
SQLite, que el evento de fin de sesión cree su registro, que las estadísticas
salgan bien, que los datos vayan a los campos correctos de ThingSpeak y que
las órdenes de TalkBack se interpreten bien. Y cierran con los comandos: uno
que recibe su respuesta y queda `OK`, y otros que son inválidos o se quedan
sin respuesta.

### El RFID y el saldo (23 pruebas)

Responden a "¿la manilla correcta paga, y paga una sola vez?". Comprueban que
el firmware y el backend escriban el UID igual (`01:02:03:04`, venga como
venga), que una manilla conocida con saldo pueda cargar y que una
desconocida, bloqueada o sin saldo no; que recargar y cobrar den las cuentas
correctas y que el saldo nunca quede negativo.

También guardan un `session_end` con su `uid` y verifican la fila en
`sesiones_carga` con su saldo restante, y luego lo reenvían para confirmar
que no se cobra dos veces. Prueban la migración sobre una base vieja sin las
columnas nuevas, que el seed no pise un saldo recargado, que el servicio del
firmware ignore la misma manilla apoyada y rechace la Red Card, y que el
backend mande `stop` si la manilla no tiene saldo.

### El estilo (1 prueba)

`test_sin_docstrings` falla si encuentra un docstring en `firmware/`,
`backend/`, `tests/` o `scripts/`. La razón es la memoria de la Pico: los
docstrings se cargan en RAM y los comentarios con `#` no, así que en este
proyecto todo se explica con comentarios.

La prueba no ejecuta los archivos: los convierte en un árbol de sintaxis
(un AST) con `ast.parse`, recorre ese árbol y, en cada módulo, clase o
función, le pregunta a `ast.get_docstring` si su primera línea es un texto.
Si encuentra alguno, anota la ruta y el nombre (por ejemplo
`tests/test_estilo.py:test_sin_docstrings`) y al final falla mostrando la
lista. Un texto entre triples comillas que no esté al principio, como un
bloque de SQL dentro de una función, no cuenta como docstring, y por eso
esos casos pasan sin problema. El archivo está comentado paso a paso por si
quieres verlo con calma.

### La lista completa

| # | Prueba | Archivo | Qué comprueba |
|---|---|---|---|
| 1 | `test_sin_docstrings` | `test_estilo.py` | que ningún `.py` tenga docstrings |
| 2 | `test_adc_a_kw_escala_y_limites` | `test_microgrid.py` | la conversión del ADC a kW y sus límites |
| 3 | `test_presupuesto_normal_respeta_maximo_del_cargador` | `test_microgrid.py` | que el máximo del cargador mande sobre el excedente |
| 4 | `test_presupuesto_limitado_por_red` | `test_microgrid.py` | el límite de red: 9 + solar − demanda |
| 5 | `test_modo_eco_usa_solo_excedente_solar` | `test_microgrid.py` | que en eco no se tome nada de la red |
| 6 | `test_respuesta_a_demanda_y_modo_fast` | `test_microgrid.py` | que la respuesta a la demanda limite y `fast` la ignore |
| 7 | `test_reduccion_por_temperatura` | `test_microgrid.py` | que a 45 °C entregue la mitad |
| 8 | `test_flujo_completo_de_sesion` | `test_microgrid.py` | una sesión entera, con su energía y su costo |
| 9 | `test_pausa_sin_potencia_minima` | `test_microgrid.py` | que por debajo de 1,4 kW se pause |
| 10 | `test_sobretemperatura_dispara_falla_y_cierra_sesion` | `test_microgrid.py` | que a 60 °C entre en falla, cierre la sesión y permita el reset |
| 11 | `test_estop_y_vehiculo_retirado` | `test_microgrid.py` | el E-STOP y la retirada del auto |
| 12 | `test_evento_de_sobrecarga_de_red` | `test_microgrid.py` | los eventos `grid_overload` y `grid_normal` |
| 13 | `test_snapshot_tiene_codigo_de_estado` | `test_microgrid.py` | el código de estado y el modo para el panel |
| 14 | `test_settings_persistencia` | `test_microgrid.py` | guardar y recuperar ajustes, y descartar valores inválidos |
| 15 | `test_longitud_restante_variable` | `test_mqtt_y_backend.py` | la longitud variable de MQTT (de 1 a 4 bytes) |
| 16 | `test_connect_con_last_will` | `test_mqtt_y_backend.py` | el `CONNECT` con *Last Will* |
| 17 | `test_publish_qos1_y_parseo` | `test_mqtt_y_backend.py` | un `PUBLISH` con QoS 1, ida y vuelta |
| 18 | `test_lecturas_idempotentes_ante_reenvio` | `test_mqtt_y_backend.py` | que reenviar no duplique lecturas |
| 19 | `test_evento_fin_de_sesion_crea_registro` | `test_mqtt_y_backend.py` | que el fin de sesión cree su fila |
| 20 | `test_estadisticas` | `test_mqtt_y_backend.py` | el conteo y el estado más frecuente |
| 21 | `test_campos_thingspeak` | `test_mqtt_y_backend.py` | el reparto en los 8 campos |
| 22 | `test_parseo_texto_talkback` | `test_mqtt_y_backend.py` | leer órdenes como `cmd:arg` y `mute:off` |
| 23 | `test_comando_con_ack` | `test_mqtt_y_backend.py` | un comando que recibe respuesta y queda `OK` |
| 24 | `test_comando_invalido_y_timeout` | `test_mqtt_y_backend.py` | un comando inválido y otro sin respuesta |
| 25–34 | `test_normalizacion_uid` (10 casos) | `test_rfid.py` | el formato único del UID, en firmware y backend |
| 35 | `test_autorizacion_conocida_desconocida_bloqueada` | `test_rfid.py` | quién puede cargar |
| 36 | `test_bloquear_y_desbloquear` | `test_rfid.py` | bloquear y desbloquear una manilla |
| 37 | `test_recarga_y_cobro` | `test_rfid.py` | recargar, cobrar y no bajar de 0 |
| 38 | `test_sesion_con_uid_se_cobra_una_sola_vez` | `test_rfid.py` | la sesión con uid, y sin doble cobro |
| 39 | `test_sesion_sin_uid_no_cobra` | `test_rfid.py` | que una sesión del botón no cobre |
| 40 | `test_sesion_con_uid_desconocido_no_cobra` | `test_rfid.py` | que un UID desconocido no cobre |
| 41 | `test_migracion_agrega_columnas_sin_perder_datos` | `test_rfid.py` | la migración de `sesiones_carga` |
| 42 | `test_seed_no_pisa_saldo_existente` | `test_rfid.py` | que reiniciar no pise un saldo |
| 43 | `test_rfid_servicio_inicia_una_sola_sesion` | `test_rfid.py` | el antirrebote y una sesión por presentación |
| 44 | `test_rfid_servicio_desconocida_no_carga` | `test_rfid.py` | el rechazo de la Red Card |
| 45 | `test_rfid_servicio_sin_vehiculo_rechaza` | `test_rfid.py` | que sin auto no se abra sesión |
| 46 | `test_backend_rechaza_manilla_sin_saldo_y_manda_stop` | `test_rfid.py` | el `stop` por falta de saldo |
| 47 | `test_backend_acepta_manilla_con_saldo` | `test_rfid.py` | que con saldo no se corte nada |
| 48–50 | `test_limite_de_un_perfil_de_carga` (3 casos) | `test_ocpp.py` | pasar un perfil de carga en W o en A a kW |
| 51 | `test_estados_motivos_e_idtag` | `test_ocpp.py` | los estados OCPP, los motivos de fin y el idTag |
| 52 | `test_tls_exige_wss` | `test_ocpp.py` | que con `OCPP_TLS=1` no se acepte `ws://` |
| 53 | `test_migracion_agrega_transaction_id_sin_borrar` | `test_ocpp.py` | la columna `ocpp_transaction_id` en una base vieja |
| 54 | `test_ids_unicos_y_timeout` | `test_ocpp.py` | ids que no se repiten y el timeout sin respuesta |
| 55 | `test_rfid_autoriza_abre_y_cierra_la_transaccion` | `test_ocpp.py` | Authorize, StartTransaction, MeterValues y StopTransaction en orden |
| 56 | `test_csms_rechaza_la_manilla_y_se_detiene` | `test_ocpp.py` | que una manilla rechazada mande un solo `stop` |
| 57 | `test_sin_conexion_guarda_start_y_stop_en_orden` | `test_ocpp.py` | la cola cuando la CSMS no está |
| 58 | `test_no_hay_doble_start_ni_stop_remoto` | `test_ocpp.py` | que no haya dos start ni un stop equivocado |
| 59 | `test_remote_start_respeta_el_veto_del_nodo_y_el_saldo` | `test_ocpp.py` | que la Pico y el saldo puedan decir que no |
| 60 | `test_perfil_de_carga_va_por_demand_response` | `test_ocpp.py` | que los perfiles terminen en `demand_response` |
| 61 | `test_integracion_gateway_y_csms_de_demo` | `test_ocpp.py` | el gateway y la CSMS de demo por WebSocket, con reconexión |
| 62 | `test_csms_exige_clave_si_hay_ocpp_password` | `test_ocpp.py` | la clave del cargador |
| 63 | `test_token_valido_alterado_y_vencido` | `test_panel_login.py` | que una cookie alterada o vencida no sirva |
| 64 | `test_login_cookie_y_sin_popup` | `test_panel_login.py` | el login, la salida y que no aparezca la ventana del navegador |
| 65 | `test_hmac_de_la_pico_igual_al_de_python` | `test_seguridad_iot.py` | que la firma de la Pico sea idéntica a la de Python |
| 66 | `test_comando_firmado_por_el_backend_se_ejecuta` | `test_seguridad_iot.py` | que un comando bien firmado se ejecute |
| 67–69 | `test_comando_alterado_o_sin_firma_se_rechaza` (3 casos) | `test_seguridad_iot.py` | firma inventada, cuerpo cambiado y comando sin firma |
| 70 | `test_comando_para_otro_nodo_o_con_otra_clave` | `test_seguridad_iot.py` | el destino y la clave, con ACK de rechazo |
| 71 | `test_comando_vencido_o_del_futuro` | `test_seguridad_iot.py` | la ventana de 5 minutos |
| 72 | `test_sin_hora_no_se_juzga_la_edad` | `test_seguridad_iot.py` | qué pasa si la Pico no tiene hora |
| 73 | `test_comando_repetido_no_se_ejecuta_dos_veces` | `test_seguridad_iot.py` | que un id repetido se ignore |
| 74 | `test_sin_clave_en_la_pico_no_obedece_a_nadie` | `test_seguridad_iot.py` | la Pico sin `CMD_KEY` |
| 75 | `test_backend_sin_clave_no_manda_comandos` | `test_seguridad_iot.py` | el backend sin `CMD_KEY` |
| 76 | `test_tls_de_la_pico_exige_ca_y_valida` | `test_seguridad_iot.py` | TLS en 8883 con la CA de Amazon y sin CA no conecta |
| 77 | `test_lista_del_backend_llega_firmada_y_la_pico_la_aplica` | `test_billetera.py` | que la lista del backend llegue firmada, retenida y la Pico la use |
| 78 | `test_lista_falsa_vieja_o_ajena_no_se_aplica` | `test_billetera.py` | firma falsa, lista vieja con más saldo y lista de otro nodo |
| 79 | `test_autorizar_sin_lista_desconocida_bloqueada_y_sin_saldo` | `test_billetera.py` | cada motivo de rechazo y el caso que sí carga |
| 80 | `test_cobro_offline_pendiente_y_confirmado` | `test_billetera.py` | dos cobros sin internet y cómo se confirman de a uno |
| 81 | `test_recarga_durante_una_carga_offline` | `test_billetera.py` | que una recarga no borre un cobro pendiente |
| 82 | `test_billetera_sobrevive_un_reinicio` | `test_billetera.py` | que la billetera se guarde en la flash y un archivo roto no tumbe el arranque |
| 83 | `test_control_corta_cuando_se_acaba_el_saldo` | `test_billetera.py` | el corte por `saldo agotado` |
| 84 | `test_backend_no_cobra_dos_veces_el_mismo_pago` | `test_billetera.py` | que el mismo `pago` no se cobre dos veces |
| 85 | `test_migracion_agrega_pago_id` | `test_billetera.py` | que una base vieja reciba la columna `pago_id` |
| 86 | `test_historial_de_pagos_por_manilla` | `test_rfid.py` | el historial de pagos, el filtro por manilla, los totales y la CLI con 3 decimales |
| 87 | `test_api_de_pagos` | `test_rfid.py` | la API `/api/pagos` con y sin filtro |
| 88 | `test_comodines_de_mqtt` | `test_modo_hibrido.py` | los comodines `+` y `#` del broker local |
| 89 | `test_certificado_para_wokwi_y_desde_2020` | `test_modo_hibrido.py` | que el certificado valga para `host.wokwi.internal` y desde 2020 |
| 90 | `test_pico_por_tls_al_broker_local` | `test_modo_hibrido.py` | la Pico publica por TLS, el backend recibe y el retenido llega tarde |
| 91 | `test_testamento_si_la_pico_desaparece` | `test_modo_hibrido.py` | el Last Will cuando la conexión se corta de golpe |
| 92 | `test_broker_con_otro_certificado_se_rechaza` | `test_modo_hibrido.py` | un broker con certificado de otra CA no pasa el TLS |
| 93 | `test_eco_de_la_nube_se_descarta_una_vez` | `test_modo_hibrido.py` | que la copia a HiveMQ no se procese dos veces |
| 94 | `test_pico_usa_hivemq_si_el_local_no_contesta` | `test_modo_hibrido.py` | el orden de los brokers: local primero, HiveMQ de respaldo |

## Cómo enseñarlas en la sustentación

Una forma que funciona bien: abre VS Code en la raíz del proyecto, abre la
terminal integrada y corre `pytest -v`, para que el jurado vea pasar las 94
una por una.

```powershell
.venv\Scripts\python -m pytest -v
```

Después abre `tests/test_microgrid.py` y señala que no importa `machine`: está
probando la máquina de estados y el cálculo de potencia sin hardware. Para
mostrar que cada prueba se puede correr sola, ejecuta una:

```powershell
.venv\Scripts\python -m pytest tests\test_mqtt_y_backend.py::test_comando_con_ack -v
```

Y conviene aclarar el alcance: las pruebas unitarias cubren la lógica; la
integración completa (sensores, actuadores, red) se demuestra en vivo con
Wokwi y el backend.

## Lo que se revisa a mano

Hay cosas que no se pueden probar con pytest y se comprueban mirando:

| Qué | Cómo | Qué deberías ver |
|---|---|---|
| El firmware en Wokwi | `python scripts\wokwi_sim.py --segundos 90` | una línea `[ev] tele ...` cada 5 s |
| El backend | `.venv\Scripts\python -m backend.main` | el panel en `http://127.0.0.1:<WEB_PORT>`, con su página de login |
| La API | `curl.exe -u admin:CLAVE http://127.0.0.1:8000/api/estado` | un JSON con `lectura` y `broker` |
| SQLite | `python -m backend.cli estadisticas --horas 24` | la tabla de históricos |
| El circuito | `python scripts\ver_circuito.py .tmp\circuito.png` | una captura del circuito actual |

## Bitácora

| Fecha | Qué se corrió | Resultado | Evidencia |
|---|---|---|---|
| 2026-12-01 | `pytest -q` | 24 passed | la terminal |
| 2026-12-01 | `pytest -q` con el RFID | 47 passed | la terminal |
| 2026-12-01 | `pytest -q` con OCPP y el login | 64 passed | la terminal |
| 2026-12-01 | backend en el puerto 8765 con la CSMS de demo | BootNotification aceptado, StatusNotification `Available` | `GET /api/ocpp` |
| 2026-12-01 | login del panel en el navegador de la app | entra con la clave y muestra el aviso de nodo sin datos | captura del panel |
| 2026-12-01 | Wokwi en VS Code + backend con OCPP: Blue Card y luego el botón SESIÓN | Authorize aceptado, StartTransaction (txId 1), MeterValues, StopTransaction con 88 Wh; la sesión en SQLite guarda el txId 1 y la manilla queda en 9.98 USD | `GET /api/ocpp` y `cli sesiones` |
| 2026-12-01 | Wokwi en VS Code: Red Card (AA:BB:CC:DD) | la Pico la rechaza sola con `rfid_denegado` y un beep; no sale ningún mensaje OCPP | la terminal serie y `cli ocpp` |
| 2026-12-01 | `pytest -q` con la seguridad IoT | 76 passed | la terminal |
| 2026-12-01 | Pico en Wokwi (VS Code) con TLS | `MQTT conectado a broker.hivemq.com:8883` con el certificado validado; `watchdog armado (8000 ms)` | la terminal serie |
| 2026-12-01 | backend con `MQTT_TLS=1` | `conectado a broker.hivemq.com:8883` | la consola del backend |
| 2026-12-01 | `ping` firmado desde el panel | OK en 4.1 s | la respuesta del panel |
| 2026-12-01 | dos `estop` publicados a mano en el broker, sin firma y con firma falsa | ambos rechazados (`cmd_rechazado`), el cargador siguió en CONNECTED | los eventos del panel |
| 2026-12-01 | Iniciar y Detener desde el panel | la tarifa (0.18 USD/kWh), el costo de la sesión y el ritmo en USD/h se ven en vivo; la respuesta larga del stop ya no se sale del recuadro | el panel |
| 2026-12-01 | Blue Card en ds8_p3 | evento `rfid` y paso a `CHARGING` | el monitor serie de Wokwi |
| 2026-12-01 | persistencia de ajustes | ida y vuelta correcta, inválidos descartados | `test_settings_persistencia` |
| 2026-12-01 | Wokwi durante 85 s | telemetría cada 5 s | `pv=4.87`, `load=3.42`, `T=31.0` |
| 2026-12-01 | backend con Wokwi | datos en SQLite y en el panel | una lectura nueva en la API |
| 2026-12-01 | `pytest -q` con la billetera | 87 passed | la terminal |
| 2026-12-01 | Wokwi: Blue Card con internet y `stop` desde el panel | la Pico cobró sola (`pago` d6f28854, saldo 9.965) y el backend quedó al día (`al_dia: true`) | la terminal serie y `/api/estado` |
| 2026-12-01 | Wokwi sin internet (la Pico apuntando a un broker que no existe): Yellow Card con 0.01 USD | la Pico la autorizó, la cortó por `saldo agotado` y al pasarla de nuevo la rechazó con `sin saldo` | la terminal serie |
| 2026-12-01 | Wokwi sin internet: Blue Card y el botón SESIÓN | cobró 0.029 USD (`pago` e5f68073), le quedaron 9.936 USD | la terminal serie |
| 2026-12-01 | se devolvió la conexión | la Pico reenvió 52 mensajes guardados; el backend cobró las dos sesiones, la Blue Card quedó en 9.936 USD en los dos lados y la Pico quedó sin pendientes | la terminal serie, `cli sesiones` y `/api/estado` |
| 2026-12-01 | `pytest -q` con el historial de pagos | 87 passed | la terminal |
| 2026-12-01 | `backend.cli pagos` con los datos de la demo | 6 pagos (5 de la azul, 1 de la amarilla), 0.129 USD en total | la terminal |
| 2026-12-01 | `pytest -q` con el modo híbrido | 94 passed | la terminal |
| 2026-12-01 | backend con el broker local | `broker local en 127.0.0.1:8884 (TLS)`, conectado al local y a HiveMQ a la vez | el log del backend y `/api/estado` |
| 2026-12-01 | una «Pico» de prueba (el cliente del firmware, desde la computadora) publica en el broker local | conectó con TLS verificado y su mensaje apareció en HiveMQ por la copia del backend | un oyente suscrito a HiveMQ |
| 2026-12-01 | Wokwi en VS Code con el backend apagado | la Pico probó el broker local dos veces (`ECONNRESET`), dijo `broker local no disponible` y se conectó a HiveMQ con TLS | la terminal serie |
| 2026-12-01 | Wokwi en VS Code con el backend prendido | `MQTT conectado con TLS (certificado verificado) a host.wokwi.internal:8884` y `usando el broker local`; el panel ve el nodo `online` vía `local` | la terminal serie y `/api/estado` |
| 2026-12-01 | la misma sesión, mirando HiveMQ desde afuera | la telemetría de ev01 (seq 25 a 28) apareció en HiveMQ por la copia del backend; ThingSpeak con 5 envíos y 0 errores; billetera al día | un oyente suscrito a HiveMQ y `/api/estado` |
| 2026-12-01 | `ver_tls.py localhost 8884 data\certs\ca.crt` | TLSv1.3, firmado por «EV SmartCharge CA local»; sin la CA, `RECHAZADO` | la terminal |
