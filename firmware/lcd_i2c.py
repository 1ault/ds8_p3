# ---------------------------------------------------------------------------
# Driver del LCD HD44780 16x2 con mochila I2C PCF8574
# ---------------------------------------------------------------------------
#
# QUE ES ESTE ARCHIVO
# -------------------
# El LCD no se conecta directo a la Pico: va soldado a una placa PCF8574, que
# es un expansor de 8 salidas controlado por I2C. La Pico le manda UN byte por
# I2C y el PCF8574 pone ese byte en sus pines P0..P7. Esos pines van al LCD.
#
# MAPA DE BITS DEL PCF8574
# ------------------------
#   bit 7  bit 6  bit 5  bit 4 | bit 3  bit 2  bit 1  bit 0
#   D7     D6     D5     D4    | BL     EN     RW     RS
#
#   RS  = P0 = 0x01 = 0000 0001  -> 0 comando, 1 dato
#   RW  = P1 = 0x02 = 0000 0010  -> no se usa (siempre 0 = escribir)
#   EN  = P2 = 0x04 = 0000 0100  -> pulso para que el LCD copie el dato
#   BL  = P3 = 0x08 = 0000 1000  -> 1 = luz de fondo encendida
#   D4..D7 = P4..P7 = 0xF0      -> los 4 bits de datos
#
# El LCD se usa en modo 4 bits: cada byte se parte en dos mitades (nibbles).
# Primero se manda la mitad alta (D7..D4) y luego la mitad baja.
#
# ANALOGIA COTIDIANA
# ------------------
# El LCD es un tablero de letras que solo entiende ordenes muy simples. La Pico
# no tiene ocho cables libres para escribirle, asi que usa una "mochila"
# (PCF8574) que recibe UN byte por un bus de dos cables (I2C) y lo reparte en
# ocho salidas. Es como dictarle una palabra por telefono a alguien que la
# escribe en un pizarron: primero le dictas la mitad de cada letra y despues la
# otra mitad, y al final avisas "listo" (el pulso EN).
#
# GLOSARIO DE ESTE ARCHIVO
# ------------------------
# - LCD: pantalla de cristal liquido. Aqui es de 16 columnas x 2 filas.
# - HD44780: el controlador que entiende los comandos del LCD. Analogia: el
#   cerebro del tablero; recibe ordenes y mueve los puntos de la pantalla.
# - PCF8574: chip "expansor" de 8 salidas controlado por I2C. Analogia: un
#   enchufe multiple que convierte 1 cable de datos en 8 salidas.
# - I2C: bus de 2 cables (SDA = datos, SCL = reloj) con direcciones. Cada
#   dispositivo tiene una direccion, como un departamento en un edificio.
# - Byte: grupo de 8 bits (0..255). Bit: un 0 o un 1. Nibble: 4 bits.
# - Hexadecimal: base 16; 0x27 = 39. Se usa porque cada digito hex son 4 bits.
# - Mascara: numero que sirve para conservar o borrar bits con &. Ejemplo:
#   b & 0xF0 conserva los 4 bits altos y borra los 4 bajos.
# - Shift (<< y >>): desplazar bits. << 4 multiplica por 16 (o pasa el nibble
#   bajo a la posicion alta). >> 4 divide por 16.
# - Pulso: cambiar una senal de 0 a 1 y volver a 0. El LCD copia el dato en la
#   bajada (cuando EN vuelve a 0).
# - DDRAM: memoria interna donde el LCD guarda los caracteres de la pantalla.
#   La fila 0 empieza en la direccion 0x00 y la fila 1 en 0x40.
# - Comando: orden para el LCD (limpiar, mover cursor). Dato: un caracter.
#   RS decide cual de los dos es: RS=0 comando, RS=1 dato.
# - ACK: en I2C, el pulso con el que el receptor confirma "recibi el byte".
#   Si falta, MicroPython lanza OSError.
# - time.sleep_ms: pausa en milisegundos (1 ms = 1/1000 s). El LCD es lento:
#   algunos comandos necesitan 2 ms y el arranque, 50 ms.
#
# HEXADECIMAL
# -----------
# Los numeros que empiezan con 0x estan en base 16:
#   0x0 = 0      0x1 = 1      0x2 = 2      0x3 = 3
#   0x4 = 4      0x5 = 5      0x6 = 6      0x7 = 7
#   0x8 = 8      0x9 = 9      0xA = 10     0xB = 11
#   0xC = 12     0xD = 13     0xE = 14     0xF = 15
# Un byte son dos digitos hex: 0x27 = 2*16 + 7 = 39; 0xF0 = 240.
# En binario, cada digito hex son 4 bits: 0xF = 1111, 0x0 = 0000.
#
# OPERADORES DE BITS
# ------------------
# &  AND: deja en 1 solo los bits que estan en 1 en AMBOS lados.
#        Se usa como MASCARA para conservar/limpiar bits.
#        Ejemplo: 0xAB & 0xF0 = 0xA0  (conserva la mitad alta, borra la baja)
#
# |  OR: pone en 1 los bits que esten en 1 en CUALQUIERA de los lados.
#        Se usa para ENCENDER un bit sin tocar los demas.
#        Ejemplo: 0x40 | 0x01 = 0x41  (enciende RS)
#
# << shift left: mueve los bits a la izquierda; cada corrimiento multiplica
#        por 2. Ejemplo: 0x04 << 4 = 0x40.
#        Aqui sirve para mover el nibble bajo (bits 0..3) a la posicion
#        alta (bits 4..7): 0x0A << 4 = 0xA0.
#
# >> shift right: mueve a la derecha; cada corrimiento divide por 2.
#
# Por que ((b << 4) & 0xF0):
#   b = 0x41 ('A')
#   b & 0xF0      = 0x40      -> nibble alto (D7..D4)
#   b << 4        = 0x410     -> el nibble bajo sube a los bits 4..7
#   (b << 4)&0xF0 = 0x10      -> se limpia lo que sobra y queda el nibble bajo
#   | rs          = 0x11      -> se enciende RS si es dato
#
# SECUENCIA DE ARRANQUE DEL HD44780
# ---------------------------------
# El LCD arranca en 8 bits y hay que convencerlo de pasar a 4 bits:
#   1. esperar 50 ms a que se estabilice la alimentacion;
#   2. mandar 0x30 tres veces (funcion set en 8 bits);
#   3. mandar 0x20 (funcion set en 4 bits);
#   4. mandar 0x28 (4 bits, 2 lineas, fuente 5x8);
#   5. mandar 0x0C (display on, cursor apagado);
#   6. mandar 0x06 (el cursor avanza a la derecha);
#   7. limpiar la pantalla.
#
# COMANDOS QUE SE USAN
# --------------------
#   0x30 = 0011 0000 -> function set, 8 bits
#   0x20 = 0010 0000 -> function set, 4 bits
#   0x28 = 0010 1000 -> 4 bits, 2 lineas, 5x8
#   0x0C = 0000 1100 -> display on, cursor off, blink off
#   0x06 = 0000 0110 -> entry mode: incrementa, sin desplazar
#   0x01 = 0000 0001 -> clear display (tarda ~2 ms)
#   0x02 = 0000 0010 -> return home (tarda ~2 ms)
#   0x80 = 1000 0000 -> set DDRAM address (bit 7 en 1)
#   0x40 = 0100 0000 -> offset de la segunda linea
#   0x80 | 0x40*row  -> direccion de la fila 0 o 1

import time

import config as cfg

# Bits del PCF8574. Se leen de config.py para no repetir valores magicos.
_RS = cfg.LCD_RS       # 0x01 = 0000 0001
_EN = cfg.LCD_EN       # 0x04 = 0000 0100
_BL = cfg.LCD_BL       # 0x08 = 0000 1000


class LcdI2C:
    # Driver minimo del LCD: convierte texto en pulsos I2C.
    #
    # Se usa desde actuators.Display (que primero comprueba con i2c.scan() que
    # la mochila exista). Un objeto LcdI2C guarda:
    #   * el bus i2c y la direccion del PCF8574;
    #   * el tamano de la pantalla (columnas y filas);
    #   * un buffer de 1 byte reutilizable (para no crear basura en cada envio);
    #   * `_shadow`: copia del texto que ya se ve, para no reescribir de mas.
    #
    # Si el LCD no responde, los metodos lanzan OSError (por ejemplo ENODEV o
    # ETIMEDOUT). Display lo captura y deja el nodo funcionando sin pantalla.
    def __init__(self, i2c, addr=cfg.LCD_ADDR, cols=cfg.LCD_COLS,
                 rows=cfg.LCD_ROWS):
        # Entradas:
        #   i2c: bus ya creado en app.py (I2C0, GP4/GP5, 100 kHz).
        #   addr: direccion I2C de la mochila, normalmente 0x27 o 0x3F.
        #   cols, rows: tamano del LCD; 16 y 2 por defecto.
        # Salida: ninguna (es el constructor).
        # Efectos: escribe por I2C y hace pausas; deja el LCD limpio y encendido.
        # Errores: OSError si el bus no responde.
        self.i2c = i2c
        self.addr = addr
        self.cols = cols
        self.rows = rows
        self.bl = _BL

        # Un solo byte reutilizable para no crear basura en cada escritura.
        # bytearray(1) es un buffer mutable de 1 byte.
        self._buf = bytearray(1)

        # Cache de lo que ya se muestra en cada fila. Si el texto no cambia,
        # no se vuelve a mandar por I2C (evita parpadeo y trafico).
        self._shadow = [" " * cols for _ in range(rows)]

        # El HD44780 necesita tiempo despues de encender.
        time.sleep_ms(cfg.LCD_BOOT_MS)

        # Secuencia de inicio explicada arriba.
        for _ in range(3):
            self._nibble(0x30)          # 0011 0000: 8 bits
            time.sleep_ms(cfg.LCD_NIBBLE_MS)
        # Tras los tres 0x30 el LCD ya acepta el modo 4 bits.
        self._nibble(0x20)              # 0010 0000: pasa a 4 bits
        self.cmd(0x28)                  # 4 bits, 2 lineas, 5x8
        self.cmd(0x0C)                  # display on, sin cursor
        self.cmd(0x06)                  # avance a la derecha
        self.clear()

    # _write: manda UN byte al PCF8574. Entrada: b (0..255) con los bits ya
    # colocados. Salida: nada. Efecto: transaccion I2C (START, direccion, byte,
    # STOP). Error: OSError si el chip no confirma (ACK).
    def _write(self, b):
        # b ya trae los bits D4..D7, RS, EN y BL en su lugar.
        # | self.bl enciende P3 sin tocar los otros bits.
        self._buf[0] = b | self.bl
        # I2C: START + direccion + 1 byte + STOP.
        # El PCF8574 copia ese byte a sus salidas P0..P7.
        self.i2c.writeto(self.addr, self._buf)

    # _nibble: manda medio byte (4 bits) con la secuencia fisica del pulso EN.
    # Entrada: b con el nibble en los bits 4..7 (ejemplo: 0x40).
    # Salida: nada. Efecto: 3 escrituras I2C por cada nibble.
    def _nibble(self, b):
        # b debe tener el nibble en los bits 4..7.
        # EN (P2) debe pasar de 0 a 1 y volver a 0: el LCD copia los datos
        # en el flanco de bajada (cuando EN vuelve a 0).
        self._write(b)                  # EN=0, datos listos
        self._write(b | _EN)            # EN=1: el LCD mira D4..D7
        self._write(b)                  # EN=0: se completa el pulso

    # _byte: parte un byte en dos nibbles y los manda en orden (alto, bajo).
    # Entrada: b (0..255); rs (0 = comando, 1 = dato). Salida: nada.
    def _byte(self, b, rs):
        # rs=0 -> comando; rs=1 -> dato (caracter).
        #
        # Mitad alta: b & 0xF0 conserva D7..D4 y borra el resto.
        # | rs enciende RS si es dato.
        self._nibble((b & 0xF0) | rs)
        #
        # Mitad baja: b << 4 sube los bits 0..3 a 4..7; & 0xF0 limpia lo
        # que haya quedado fuera; | rs enciende RS si es dato.
        self._nibble(((b << 4) & 0xF0) | rs)

    # cmd: manda un comando (RS=0). Entrada: c (codigo del comando, 0..255).
    # Salida: nada. Efecto: espera 2 ms extra en clear y home, que son lentos.
    def cmd(self, c):
        # Los comandos van con RS=0.
        self._byte(c, 0)
        # Clear (0x01) y home (0x02) necesitan ~2 ms antes del siguiente.
        if c in (0x01, 0x02):
            time.sleep_ms(cfg.LCD_CMD_MS)

    # clear: borra la pantalla y la cache. Entrada: ninguna. Salida: nada.
    # Efecto: comando 0x01 (tarda ~2 ms) y `_shadow` vuelve a espacios.
    def clear(self):
        # 0x01 = clear display; ademas borra la cache local.
        self.cmd(0x01)
        self._shadow = [" " * self.cols for _ in range(self.rows)]

    # line: escribe una fila completa. Entradas: row (0 o 1) y texto (str).
    # Salida: nada. Efecto: fija la direccion DDRAM y manda los 16 caracteres.
    # Error: IndexError si row no es 0 ni 1 (no existe esa fila en _shadow).
    def line(self, row, texto):
        # Rellena o recorta a 16 columnas para no desbordar la linea.
        texto = (texto + " " * self.cols)[: self.cols]

        # Si el texto es igual al que ya se ve, no se manda nada.
        if self._shadow[row] == texto:
            return
        self._shadow[row] = texto

        # Direccion DDRAM:
        #   fila 0 -> 0x00; fila 1 -> 0x40
        #   0x80 | direccion = comando "set DDRAM address".
        # 0x40 * row: row=0 -> 0; row=1 -> 0x40.
        self.cmd(0x80 | (0x40 * row))

        # Cada caracter se manda como DATO (RS=1).
        # ord(ch) devuelve el codigo ASCII; & 0xFF lo deja en un byte.
        for ch in texto:
            self._byte(ord(ch) & 0xFF, _RS)
