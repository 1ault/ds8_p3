# EV SmartCharge — proyecto para Wokwi (web)

Nodo de carga para vehículo eléctrico con **Raspberry Pi Pico W** y
**MicroPython**, simulado en <https://wokwi.com>.

El diseño del circuito (dos breadboards, pines y colores) está explicado en
[`docs/circuito.md`](../docs/circuito.md).

## Proyectos ya cargados

| Proyecto | Enlace | Estado |
|---|---|---|
| **ds8_p3 (principal)** | <https://wokwi.com/projects/481987577531457537> | circuito actual: 20 partes, 62 conexiones, relé y RFID; ejecuta |
| Copia de referencia anterior | <https://wokwi.com/projects/481987487162024961> | layout full-board de 19 partes/98 conexiones, con firmware |
| Solo circuito anterior | <https://wokwi.com/projects/481987387493791745> | full-board de 19/98 conexiones, sin código |

## Importarlo en Wokwi (5 minutos)

1. Entra a <https://wokwi.com> y crea un proyecto
   **MicroPython on Raspberry Pi Pico W** (New Project → Raspberry Pi Pico W).
2. En la pestaña de archivos, sube los `.py` de esta carpeta manteniendo los
   nombres:
   - `main.py` (obligatorio: Wokwi ejecuta este archivo)
   - `config.py`, `app.py`, `microgrid.py`, `sensors.py`, `actuators.py`,
     `lcd_i2c.py`, `storage.py`, `clock.py`, `mqtt_client.py`, `net.py`,
     `commands.py`, `control.py`, `inputs.py`, `network_runner.py`,
     `tasks.py`, `utils.py`
3. Abre la pestaña `diagram.json` y pega el contenido de
   [`diagram.json`](diagram.json) de esta carpeta.
4. Pulsa **Play**.

> También puedes usar **⋮ → Import / Export** y pegar el `diagram.json`
> completo si prefieres no subir archivo por archivo.

## Qué debe verse

En el monitor serie:

```
[ev] arranque firmware 1.0.0 (ev01)
[ev] WiFi conectado: 10.13.37.2
[ev] LCD listo en 0x27
[ev] reloj sincronizado (ntp|http): ...
[ev] evento online
[ev] tele seq=3 CONNECTED pv=4.87 load=3.42 ... T=31.0 dist=35.5
```

En el circuito:

- el LCD muestra potencia, estado y energía de la sesión;
- el LED RGB cambia de color según el estado (verde libre, cian conectado,
  azul cargando, ámbar en pausa, rojo en falla);
- el sonar marca el vehículo a menos de 60 cm (por defecto 35 cm);
- al pulsar **SESIÓN** empieza la carga y el relé cierra el contacto;
- al pulsar **E-STOP** el relé se abre y el buzzer suena.

## Credenciales de red

`Wokwi-GUEST` no lleva contraseña y da salida real a Internet; es lo que
permite llegar a `broker.hivemq.com`. No hay que configurar nada.

## Notas

- El broker es público y los tópicos son fijos (`ds8/evcharge/ev01/#`). No
  publiques datos reales ahí; para producción usa un broker con credenciales
  y TLS.
- Si Wokwi-GUEST no entrega IP, detén la simulación y vuelve a empezar. El
  firmware reintenta WiFi y MQTT solo.
- El firmware de MicroPython (`.uf2`) no se versiona; Wokwi web ya trae el
  suyo. Para VS Code mira [`README_VSCODE.md`](README_VSCODE.md).
- En hardware real, el `ECHO` del HC-SR04 es de 5 V y necesita un divisor
  antes de GP16; el DHT22 necesita un pull-up de 10 kΩ. Wokwi no lo exige.
