# Circuito en Wokwi: disposición, pines y cableado

El circuito completo está en [`firmware/diagram.json`](../firmware/diagram.json).
Se genera con [`scripts/generar_diagrama.py`](../scripts/generar_diagrama.py) y se
valida con [`scripts/validar_circuito.py`](../scripts/validar_circuito.py).

> **Estado del repositorio (29/11/2026).** Este documento describe el **diseño
> de referencia** (dos breadboards de 830 puntos, 19 partes, relé). El
> `diagram.json` actual es una variante de **dos half breadboards, 18 partes y
> 51 conexiones, sin relé**; GP2 va directo al LED de salida EV. Antes de
> entregar hay que unificar el diagrama y regenerar capturas/ZIP/PDF. Ver
> [`checklist.md`](checklist.md) y
> [`cumplimiento_requisitos.md`](cumplimiento_requisitos.md).

## Reglas de disposición

1. **Dos breadboards de 830 puntos**, lado a lado (`bb1` en `left=0`,
   `bb2` en `left=674`), alineadas.
2. **Solo la Pico W va insertada**, entre las columnas 22 y 41 de `bb1`
   (GP0–GP15 en la fila `h`; GP16–VBUS en la fila `c`). Es la única parte con
   `rotate` (270°), porque de otra forma sus 40 pines no entran en los agujeros.
3. **Los 16 módulos van fuera de las placas**, en una sola fila horizontal
   sobre el espacio libre, con la parte superior alineada y **sin girar**
   (`rotate` omitido). Wokwi tiene problemas al rotar partes; aquí no se rota
   ninguna.
4. **Nada se superpone**: cada módulo tiene su caja reservada y ningún cable
   pasa por encima del cuerpo de otro componente.
5. **Las dos placas se usan**: los módulos que quedan sobre `bb2` bajan a una
   columna propia (fila `b`) y un puente sale de esa columna hacia la columna
   del pin de la Pico en `bb1`.

## Colores

| Color | Uso |
|---|---|
| Rojo | 3V3 y 5 V (VBUS) |
| Negro | GND |
| Verde, morado, naranja, magenta, lima, azul, blanco, cian, violeta, dorado | una señal por color |

## Mapa de pines

### Señales

| Componente | Pata | Pin de la Pico | Color |
|---|---|---|---|
| DHT22 | SDA | GP28 | verde |
| Potenciómetro | SIG | GP27 | morado |
| LDR | AO | GP26 | naranja |
| LED RGB (R, con 220 Ω) | — | GP22 | magenta |
| LED RGB (G, con 220 Ω) | — | GP21 | lima |
| LED RGB (B, con 220 Ω) | — | GP20 | azul |
| Pulsador E-STOP | 1.r | GP19 | blanco |
| Pulsador SESIÓN | 1.r | GP18 | cian |
| HC-SR04 | TRIG | GP17 | violeta |
| HC-SR04 | ECHO | GP16 | dorado |
| Relé | IN | GP2 | naranja |
| Servo | PWM | GP3 | naranja |
| LCD I²C | SDA | GP4 | azul |
| LCD I²C | SCL | GP5 | dorado |
| Buzzer | 2 | GP6 | morado |

### Alimentación

| Red | Patas |
|---|---|
| 3V3 | DHT22 VCC, LDR VCC, potenciómetro VCC, LCD VCC, relé COM, Pico 3V3 |
| 5 V (VBUS) | relé VCC, servo V+, HC-SR04 VCC, Pico VBUS |
| GND | DHT22, LDR, potenciómetro, LCD, RGB COM, LED EV cátodo, pulsadores 2.r, buzzer 1, relé, servo, HC-SR04 y Pico GND |

La salida EV no ocupa GPIO: el contacto **NO** del relé alimenta la resistencia
de 220 Ω y el LED amarillo; cuando el relé cierra, el LED enciende.

## Cómo regenerar y validar

```powershell
# regenera firmware/diagram.json y ejecuta el validador
.venv\Scripts\python scripts\generar_diagrama.py

# solo valida el JSON actual
.venv\Scripts\python scripts\validar_circuito.py

# lo abre en Wokwi (Chrome headless) y guarda una captura
.venv\Scripts\python scripts\ver_circuito.py .tmp\circuito.png
```

El validador comprueba ids, pines existentes, que la Pico sea la única parte
girada, que no haya solapes, que ningún cable cruce otro componente y que los
colores correspondan a GND / alimentación / señal.

## Notas de hardware real

- El **HC-SR04** se alimenta a 5 V y su `ECHO` entrega 5 V. En una Pico real
  hay que intercalar un divisor (por ejemplo 1 kΩ / 2 kΩ) antes de GP16; en
  Wokwi se conecta directo.
- El **DHT22** necesita una resistencia de *pull-up* de 10 kΩ entre `SDA` y
  3V3 en hardware real; Wokwi lo simula sin ella.
- El **servo** y el **relé** consumen más de lo que conviene sacar del 3V3 de
  la Pico: usa una fuente de 5 V para ambos y une las tierras.
