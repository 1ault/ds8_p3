# Driver minimo para LCD HD44780 16x2 con mochila I2C PCF8574.
#
# Mapa de bits de la mochila: P0=RS, P1=RW, P2=EN, P3=luz de fondo,
# P4..P7 = D4..D7 (modo de 4 bits).

import time

import config as cfg

_RS = cfg.LCD_RS
_EN = cfg.LCD_EN
_BL = cfg.LCD_BL


class LcdI2C:
    def __init__(self, i2c, addr=cfg.LCD_ADDR, cols=cfg.LCD_COLS, rows=cfg.LCD_ROWS):
        self.i2c = i2c
        self.addr = addr
        self.cols = cols
        self.rows = rows
        self.bl = _BL
        self._buf = bytearray(1)
        self._shadow = [" " * cols for _ in range(rows)]
        time.sleep_ms(cfg.LCD_BOOT_MS)
        for _ in range(3):              # secuencia de inicio en 8 bits
            self._nibble(0x30)
            time.sleep_ms(cfg.LCD_NIBBLE_MS)
        self._nibble(0x20)              # pasa a 4 bits
        self.cmd(0x28)                  # 2 lineas, 5x8
        self.cmd(0x0C)                  # display on, sin cursor
        self.cmd(0x06)                  # avance a la derecha
        self.clear()

    def _write(self, b):
        self._buf[0] = b | self.bl
        self.i2c.writeto(self.addr, self._buf)

    def _nibble(self, b):
        self._write(b)
        self._write(b | _EN)
        self._write(b)

    def _byte(self, b, rs):
        self._nibble((b & 0xF0) | rs)
        self._nibble(((b << 4) & 0xF0) | rs)

    def cmd(self, c):
        self._byte(c, 0)
        if c in (0x01, 0x02):
            time.sleep_ms(cfg.LCD_CMD_MS)

    def clear(self):
        self.cmd(0x01)
        self._shadow = [" " * self.cols for _ in range(self.rows)]

    def line(self, row, texto):
        # Escribe una linea completa; solo transmite si cambio (evita parpadeo).
        texto = (texto + " " * self.cols)[: self.cols]
        if self._shadow[row] == texto:
            return
        self._shadow[row] = texto
        self.cmd(0x80 | (0x40 * row))
        for ch in texto:
            self._byte(ord(ch) & 0xFF, _RS)
