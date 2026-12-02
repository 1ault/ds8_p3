# El circuito en Wokwi

Este documento cuenta cómo está armado el circuito del cargador: qué hay en
cada lugar, a qué pin va cada cosa y por qué se decidió así. El circuito vive
en [`firmware/diagram.json`](../firmware/diagram.json) y es exactamente el
mismo que tiene el proyecto
[ds8_p3 en Wokwi](https://wokwi.com/projects/481987577531457537), así que lo
que ves aquí es lo que ves al abrirlo en el navegador.

![Circuito actual](capturas/wokwi_00_circuito_actual.png)

Hoy son **20 partes y 62 conexiones**: los 16 módulos con los que arrancó el
proyecto, más el **relé** que hace de contactor y el **lector RFID MFRC522**
con el que se paga cada sesión desde un saldo prepago simulado. Cómo funciona
el pago se explica en [`ocpp_rfid.md`](ocpp_rfid.md).

## Cómo está repartido

Hay dos *half breadboards* y la Pico W va en medio de las dos, girada para
que sus dos filas de pines queden horizontales. Las placas no están para
"enchufar" módulos, sino sobre todo para repartir la alimentación: sus rieles
llevan 3V3 y GND a casi todo el circuito.

La placa de la **izquierda** alimenta lo que está a ese lado: el relé, el
potenciómetro, el LED amarillo de "Salida EV", el buzzer, el LCD, la
fotorresistencia y el servo. La de la **derecha** tiene insertados los dos
pulsadores (el rojo de E-STOP y el verde de SESIÓN) y desde sus rieles se
alimentan el DHT22, el LED RGB, el sensor ultrasónico y el lector RFID.

Arriba quedan los módulos que uno quiere ver de un vistazo (el LCD, el
DHT22, el LED RGB, el HC-SR04, el potenciómetro, el LED de salida y el
buzzer). A la izquierda están el relé y la fotorresistencia, y abajo el
lector RFID y el servo.

Todos los cables van en ángulo recto y cada señal tiene su propio color; el
rojo es siempre alimentación y el negro siempre tierra. Los siete cables del
lector RFID bajan juntos desde la Pico, en paralelo y sin cruzarse, y el de
3.3V rodea el lector por debajo hasta el riel.

## A qué pin va cada cosa

| Componente | Pata | Pin de la Pico | Color del cable |
|---|---|---|---|
| DHT22 | SDA | GP28 | verde |
| Potenciómetro | SIG | GP27 | morado |
| Fotorresistencia (LDR) | AO | GP26 | naranja |
| LED RGB, rojo (con 220 Ω) | — | GP22 | rojo |
| LED RGB, verde (con 220 Ω) | — | GP21 | lima |
| LED RGB, azul (con 220 Ω) | — | GP20 | azul |
| Pulsador E-STOP | columna 10 de la placa derecha | GP19 | blanco |
| Pulsador SESIÓN | columna 22 de la placa derecha | GP18 | cian |
| HC-SR04 | TRIG | GP17 | violeta |
| HC-SR04 | ECHO | GP16 | naranja |
| Relé | IN | GP2 | naranja |
| Servo | PWM | GP3 | naranja |
| LCD I²C | SDA | GP4 | azul |
| LCD I²C | SCL | GP5 | dorado |
| Buzzer | 2 | GP6 | blanco |
| RFID MFRC522 | MISO | GP8 | morado |
| RFID MFRC522 | RST | GP9 | gris |
| RFID MFRC522 | SCK | GP10 | azul |
| RFID MFRC522 | MOSI | GP11 | naranja |
| RFID MFRC522 | SDA (CS) | GP13 | verde |

El `IRQ` del lector queda sin conectar; para leer una tarjeta basta con
preguntarle al lector cada cierto tiempo (el firmware lo hace cada 250 ms).

Sobre los pines del RFID hay una decisión que vale la pena explicar. El
lector va por **SPI1**, el bus SPI por hardware de la Pico, y ese bus solo
acepta ciertos pines: el reloj (SCK) en GP10 o GP14, los datos de salida
(MOSI) en GP11 o GP15 y los de entrada (MISO) en GP8 o GP12. Elegimos GP10,
GP11 y GP8 porque quedan pegados al lector en el borde inferior de la Pico.
La selección del chip (GP13) y el reinicio (GP9) son pines comunes que el
firmware maneja a mano.

En un primer intento probamos un bloque seguido de GP9 a GP13 para que los
cables no se cruzaran, pero con ese orden MISO y SCK caían en pines que SPI1
no acepta. Por eso el cable de MISO, que sale de GP8, cruza los de GP9 y de
la tierra: es el precio de usar el bus por hardware, y vale la pena.

## La alimentación

Los cuatro rieles positivos de las dos placas están unidos entre sí y todos
llevan **3V3**, que sale de la Pico. Los rieles negativos llevan **GND**. Así,
cualquier módulo toma corriente del riel que le queda más cerca.

La única excepción es la bobina del relé, que se alimenta de **VBUS** (los 5 V
del USB), porque un módulo de relé real está pensado para 5 V.

## El relé y la salida al vehículo

El relé hace el papel del contactor de un cargador de verdad: cuando el
firmware decide que hay que cargar, cierra el relé y la "corriente" llega al
vehículo. En la simulación ese vehículo es el LED amarillo de "Salida EV".

Las conexiones quedan así: `IN` va a GP2, que es el pin con el que el
firmware lo controla; `VCC` va a VBUS y `GND` al riel de tierra. Del lado del
contacto, `COM` toma 3V3 del riel y `NO` (normalmente abierto) va a la
resistencia de 220 Ω del LED amarillo. Cuando el relé cierra, el LED se
enciende.

El contacto `NC` (normalmente cerrado) se dejó libre a propósito: si se
conectara, el LED estaría encendido justo cuando el relé está abierto, que es
lo contrario de lo que queremos.

## Cómo sacar una captura nueva

Si cambias el circuito y quieres una imagen actualizada, este script abre el
`diagram.json` en Wokwi con un Chrome sin ventana y guarda la captura:

```powershell
.venv\Scripts\python scripts\ver_circuito.py .tmp\circuito.png
```

En el repositorio también están `scripts/generar_diagrama.py` y
`scripts/validar_circuito.py`, pero son de un diseño anterior en el que el
circuito se generaba por código sobre dos breadboards grandes. El circuito
actual se armó a mano en Wokwi, así que esos dos scripts ya no aplican; de
hecho, el validador se detiene al encontrar el lector RFID porque no lo
conoce.

## Si algún día se arma en físico

Wokwi es bastante permisivo con algunas cosas que en una protoboard real
importan:

- El **servo** y el **HC-SR04** están conectados al riel de 3V3 porque en la
  simulación funcionan igual, pero en la vida real necesitan 5 V. Habría que
  alimentarlos desde VBUS o desde una fuente aparte, uniendo las tierras.
- El pin `ECHO` del HC-SR04 devuelve 5 V, y la Pico solo tolera 3,3 V. Hace
  falta un divisor de tensión (por ejemplo 1 kΩ y 2 kΩ) antes de GP16.
- El **DHT22** necesita una resistencia de *pull-up* de 10 kΩ entre su pin de
  datos y 3V3; Wokwi la simula sin que la pongas.
- El contacto del **relé** aquí solo enciende un LED. En un cargador real ese
  contacto movería el contactor de potencia, que es otra escala de corriente
  completamente distinta.
