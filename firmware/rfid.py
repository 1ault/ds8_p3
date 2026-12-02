# ---------------------------------------------------------------------------
# Driver minimo del lector RFID MFRC522 por SPI.
# ---------------------------------------------------------------------------
#
# QUE ES ESTE ARCHIVO
# -------------------
# Habla con el chip MFRC522 (el lector de 13,56 MHz) y devuelve el UID de la
# manilla o tarjeta que se acerca, ya normalizado como "01:02:03:04". No sabe
# nada de sesiones, saldo ni MQTT: eso lo decide control.py. Asi el driver se
# puede cambiar (otro lector, otra placa) sin tocar la logica.
#
# Solo hace lo necesario para leer el UID de una tarjeta ISO 14443A (MIFARE):
#   1. REQA        "hay alguna tarjeta en el campo?"            (comando 0x26)
#   2. ANTICOLL 1  "dime los primeros 4 bytes de tu UID"        (0x93 0x20)
#   3. si el UID es de 7 bytes (el primer byte es 0x88, el "cascade tag"):
#        SELECT 1  "te elijo a ti" con CRC                      (0x93 0x70 ...)
#        ANTICOLL 2 "dime los 4 bytes que faltan"               (0x95 0x20)
# No lee ni escribe bloques de memoria ni usa claves: para identificar una
# manilla basta con su UID.
#
# REGISTROS DEL MFRC522 QUE SE USAN
# ---------------------------------
# | Registro      | Dir  | Para que                                         |
# |---------------|------|--------------------------------------------------|
# | CommandReg    | 0x01 | ordenar Idle, CalcCRC, Transceive, SoftReset     |
# | ComIEnReg     | 0x02 | que interrupciones internas se habilitan         |
# | ComIrqReg     | 0x04 | banderas: termino, timeout, error                |
# | DivIrqReg     | 0x05 | bandera de "CRC calculado"                       |
# | ErrorReg      | 0x06 | errores de protocolo, paridad, colision          |
# | FIFODataReg   | 0x09 | la cola de 64 bytes para enviar y recibir        |
# | FIFOLevelReg  | 0x0A | cuantos bytes hay en la cola; bit 7 la vacia     |
# | ControlReg    | 0x0C | bits validos del ultimo byte recibido            |
# | BitFramingReg | 0x0D | bits del ultimo byte a enviar; bit 7 = StartSend |
# | ModeReg       | 0x11 | valor inicial del CRC (0x6363 de ISO 14443A)     |
# | TxControlReg  | 0x14 | encender la antena (bits 0 y 1)                  |
# | TxASKReg      | 0x15 | modulacion ASK al 100 %                          |
# | CRCResultReg  | 0x21 | resultado del CRC (0x21 alto, 0x22 bajo)         |
# | TModeReg ...  | 0x2A | temporizador interno: timeout de ~25 ms          |
#
# COMO SE DIRECCIONA UN REGISTRO POR SPI
# --------------------------------------
# El primer byte de cada transferencia es (direccion << 1). El bit 7 indica
# lectura (1) o escritura (0) y el bit 0 siempre va en 0. Ejemplo: leer
# ComIrqReg (0x04) envia 0x88; escribir CommandReg (0x01) envia 0x02.
#
# POR QUE NO SE IMPORTA `machine` ARRIBA
# --------------------------------------
# `normalizar_uid` es una funcion pura y las pruebas la usan en CPython, donde
# `machine` no existe. Por eso `machine` solo se importa dentro de `crear()`.

# `time` solo se usa en init() para la pausa tras el reinicio del chip.
import time

# Comandos del MFRC522 (se escriben en CommandReg).
_CMD_IDLE = 0x00
_CMD_CALC_CRC = 0x03
_CMD_TRANSCEIVE = 0x0C
_CMD_SOFT_RESET = 0x0F

# Comandos ISO 14443A que se envian a la tarjeta.
_PICC_REQA = 0x26          # pedido a tarjetas en reposo
_PICC_SEL_CL1 = 0x93       # anticolision / seleccion, nivel 1
_PICC_SEL_CL2 = 0x95       # anticolision / seleccion, nivel 2 (UID de 7 bytes)
_PICC_CASCADE_TAG = 0x88   # primer byte del nivel 1 cuando el UID es largo

# Resultados internos de una transferencia.
OK = 0
SIN_TARJETA = 1
ERROR = 2

# Vueltas maximas esperando a que el chip termine. Cada vuelta es una lectura
# SPI (~20 us a 1 MHz), asi que 2000 vueltas son ~40 ms como mucho. El propio
# temporizador del chip corta antes (~25 ms) cuando no hay tarjeta.
_ESPERA_MAX = 2000


# normalizar_uid: lleva cualquier forma de UID al formato unico del proyecto.
# Entradas: `uid`, que puede ser
#   - una lista o bytes de 4 o 7 enteros: [1, 2, 3, 4];
#   - un texto con o sin separadores: "01:02:03:04", "01-02-03-04",
#     "01 02 03 04", "01020304" o en minusculas "aa:bb:cc:dd".
# Salidas: texto en mayusculas con ":" entre bytes ("01:02:03:04"), o None si
#   el valor no es un UID valido de 4 o 7 bytes.
# Errores: ninguno; lo invalido devuelve None en vez de lanzar.
# Quien la usa: MFRC522.read_uid y las pruebas; el backend tiene su copia en
#   backend/storage.py porque no puede importar el firmware.
# Ejemplo real: normalizar_uid([0xAA, 0xBB, 0xCC, 0xDD]) -> "AA:BB:CC:DD".
def normalizar_uid(uid):
    # Un texto se limpia de separadores y se parte en pares hexadecimales.
    if isinstance(uid, str):
        limpio = uid.strip().upper()
        # Se quitan los tres separadores habituales; asi "01-02" y "01 02"
        # terminan igual que "01:02".
        for sep in (":", "-", " "):
            limpio = limpio.replace(sep, "")
        # 8 caracteres = 4 bytes; 14 caracteres = 7 bytes. Otro largo no es UID.
        if len(limpio) not in (8, 14):
            return None
        try:
            datos = [int(limpio[i:i + 2], 16) for i in range(0, len(limpio), 2)]
        except ValueError:
            return None
    # Una lista, tupla o bytes se toma tal cual.
    else:
        try:
            datos = list(uid)
        except TypeError:
            return None
    # Solo UID de 4 bytes (simple) o 7 bytes (doble) son validos aqui.
    if len(datos) not in (4, 7):
        return None
    # Cada byte tiene que caber en 0..255; si no, no es un UID real.
    for b in datos:
        # Un byte fuera de rango invalida todo el UID.
        if not isinstance(b, int) or b < 0 or b > 255:
            return None
    return ":".join("%02X" % b for b in datos)


# MFRC522: el lector. Recibe el bus SPI ya creado y los pines CS y RST.
# Entradas: spi (machine.SPI), cs (Pin de salida), rst (Pin de salida).
# Efectos: al crearlo reinicia el chip, lo configura y enciende la antena.
# Errores: si el chip no responde, `version()` devuelve 0x00 o 0xFF y
#   `read_uid()` simplemente nunca encuentra tarjetas; no lanza.
# Quien lo usa: control.py (RfidService) a traves de `crear()`.
# Ejemplo real: lector = crear(cfg); lector.read_uid() -> "01:02:03:04".
class MFRC522:
    def __init__(self, spi, cs, rst):
        self.spi = spi
        self.cs = cs
        self.rst = rst
        # CS en alto = chip sin seleccionar mientras no se habla con el.
        self.cs.value(1)
        # RST en bajo y luego en alto despierta el chip desde apagado.
        self.rst.value(0)
        self.rst.value(1)
        self.init()

    # _wreg: escribe un byte en un registro.
    # Ejemplo: _wreg(0x01, 0x0F) envia 0x02 0x0F (SoftReset).
    def _wreg(self, reg, valor):
        self.cs.value(0)
        self.spi.write(bytes(((reg << 1) & 0x7E, valor & 0xFF)))
        self.cs.value(1)

    # _rreg: lee un byte de un registro.
    # Ejemplo: _rreg(0x37) envia 0xEE y devuelve la version del chip.
    def _rreg(self, reg):
        self.cs.value(0)
        self.spi.write(bytes((((reg << 1) & 0x7E) | 0x80,)))
        valor = self.spi.read(1)
        self.cs.value(1)
        return valor[0]

    # _set_bits / _clear_bits: encienden o apagan bits sin tocar los demas.
    def _set_bits(self, reg, mascara):
        self._wreg(reg, self._rreg(reg) | mascara)

    def _clear_bits(self, reg, mascara):
        self._wreg(reg, self._rreg(reg) & (~mascara & 0xFF))

    # init: deja el chip listo para leer tarjetas ISO 14443A.
    # Valores (los mismos de la hoja de datos y de las librerias habituales):
    #   TModeReg 0x8D + TPrescalerReg 0x3E -> el temporizador cuenta a ~40 kHz;
    #   TReloadReg 30 -> timeout de ~25 ms si la tarjeta no contesta;
    #   TxASKReg 0x40 -> modulacion ASK al 100 %, la que exige 14443A;
    #   ModeReg 0x3D -> CRC con valor inicial 0x6363.
    def init(self):
        self._wreg(0x01, _CMD_SOFT_RESET)
        # Tras el SoftReset el oscilador del chip tarda unos ms en arrancar;
        # 50 ms es el margen habitual antes de escribir otros registros.
        time.sleep_ms(50)
        self._wreg(0x2A, 0x8D)
        self._wreg(0x2B, 0x3E)
        self._wreg(0x2D, 30)
        self._wreg(0x2C, 0)
        self._wreg(0x15, 0x40)
        self._wreg(0x11, 0x3D)
        self.antenna_on()

    # antenna_on: enciende los dos transmisores TX1 y TX2 (bits 0 y 1).
    def antenna_on(self):
        # Solo se escribe si alguno de los dos bits esta apagado.
        if (self._rreg(0x14) & 0x03) != 0x03:
            self._set_bits(0x14, 0x03)

    # version: lee VersionReg (0x37). 0x91/0x92 = MFRC522 real; otros valores
    # indican un clon o un cable mal puesto. Solo se usa para el log.
    def version(self):
        return self._rreg(0x37)

    # _transceive: envia bytes a la tarjeta y recoge la respuesta.
    # Entradas: `datos`, lista de bytes a enviar.
    # Salidas: (estado, respuesta, bits) donde estado es OK, SIN_TARJETA o
    #   ERROR, respuesta es la lista de bytes recibidos y bits cuantos bits
    #   validos llegaron (REQA responde 16 bits; ANTICOLL 40; SELECT 24).
    def _transceive(self, datos):
        # 0x77 habilita las interrupciones internas de fin, error y timeout;
        # 0x30 son las dos banderas que indican "termino la recepcion".
        irq_en = 0x77
        espera = 0x30
        self._wreg(0x02, irq_en | 0x80)
        self._clear_bits(0x04, 0x80)
        self._set_bits(0x0A, 0x80)
        self._wreg(0x01, _CMD_IDLE)
        # Se cargan los bytes en la FIFO del chip, uno por uno.
        for b in datos:
            self._wreg(0x09, b)
        self._wreg(0x01, _CMD_TRANSCEIVE)
        self._set_bits(0x0D, 0x80)
        vueltas = _ESPERA_MAX
        n = 0
        # Se espera a que el chip avise que termino (bits 0x30) o que se
        # vencio su temporizador (bit 0x01, "no hubo respuesta").
        while True:
            n = self._rreg(0x04)
            vueltas -= 1
            # Se corta al agotar las vueltas, por timeout o por fin de envio.
            if vueltas == 0 or (n & 0x01) or (n & espera):
                break
        self._clear_bits(0x0D, 0x80)
        # Sin vueltas restantes: el chip no contesto en absoluto.
        if vueltas == 0:
            return ERROR, [], 0
        # Bits de error: BufferOvfl, ColErr, ParityErr, ProtocolErr.
        if self._rreg(0x06) & 0x1B:
            return ERROR, [], 0
        # El temporizador vencio: no hay tarjeta en el campo.
        if n & irq_en & 0x01:
            return SIN_TARJETA, [], 0
        cantidad = self._rreg(0x0A)
        ultimos = self._rreg(0x0C) & 0x07
        # Si el ultimo byte llego incompleto, se cuentan solo sus bits validos.
        if ultimos:
            bits = (cantidad - 1) * 8 + ultimos
        else:
            bits = cantidad * 8
        # La FIFO tiene 64 bytes, pero una respuesta util nunca pasa de 16.
        if cantidad == 0:
            cantidad = 1
        elif cantidad > 16:
            cantidad = 16
        respuesta = self._read_fifo(cantidad)
        return OK, respuesta, bits

    # _read_fifo: lee `n` bytes de la FIFO en UNA sola transferencia SPI.
    # Se envia la direccion de lectura de FIFODataReg (0x92) n veces y un 0x00
    # al final; cada byte de respuesta llega un ciclo despues de su direccion,
    # por eso se descarta el primero. Es la forma que indica la hoja de datos
    # (y la que usa la libreria MFRC522 de Arduino). Leerla byte a byte con
    # _rreg pierde datos en el simulador de Wokwi: cada transferencia corta
    # saca dos bytes de la FIFO y el UID llegaba como [1, 3, 4, 0, 0].
    def _read_fifo(self, n):
        direccion = ((0x09 << 1) & 0x7E) | 0x80
        enviar = bytes([direccion] * n + [0])
        recibido = bytearray(n + 1)
        self.cs.value(0)
        self.spi.write_readinto(enviar, recibido)
        self.cs.value(1)
        return list(recibido[1:])

    # _crc: le pide al chip que calcule el CRC_A de ISO 14443A.
    # Salidas: [byte_bajo, byte_alto], que se agregan al final del SELECT.
    def _crc(self, datos):
        self._clear_bits(0x05, 0x04)
        self._set_bits(0x0A, 0x80)
        # Los datos se cargan en la FIFO y el chip calcula sobre ellos.
        for b in datos:
            self._wreg(0x09, b)
        self._wreg(0x01, _CMD_CALC_CRC)
        vueltas = 255
        # Se espera el bit CRCIRq (0x04) de DivIrqReg.
        while True:
            vueltas -= 1
            # Se corta cuando el CRC esta listo o se agotan las vueltas.
            if vueltas == 0 or (self._rreg(0x05) & 0x04):
                break
        return [self._rreg(0x22), self._rreg(0x21)]

    # _request: manda REQA con 7 bits (asi lo pide la norma) y espera ATQA.
    def _request(self):
        self._wreg(0x0D, 0x07)
        estado, _resp, bits = self._transceive([_PICC_REQA])
        # La respuesta valida (ATQA) son exactamente 2 bytes = 16 bits.
        if estado != OK or bits != 0x10:
            return ERROR if estado == OK else estado
        return OK

    # _anticoll: pide 4 bytes de UID mas el byte de control (BCC).
    # Entradas: nivel = 0x93 (primer nivel) o 0x95 (segundo nivel).
    # Salidas: (estado, [b0, b1, b2, b3, bcc]).
    def _anticoll(self, nivel):
        self._wreg(0x0D, 0x00)
        estado, resp, _bits = self._transceive([nivel, 0x20])
        # Se necesitan 5 bytes: 4 de UID y el BCC.
        if estado != OK or len(resp) != 5:
            return ERROR, []
        # El BCC es el XOR de los 4 bytes; si no coincide, hubo ruido.
        bcc = resp[0] ^ resp[1] ^ resp[2] ^ resp[3]
        if bcc != resp[4]:
            return ERROR, []
        return OK, resp

    # _select: elige la tarjeta en un nivel para poder pedir el siguiente.
    def _select(self, nivel, resp5):
        trama = [nivel, 0x70] + resp5[:5]
        trama += self._crc(trama)
        self._wreg(0x0D, 0x00)
        estado, _resp, bits = self._transceive(trama)
        # La respuesta SAK son 3 bytes (1 de dato + 2 de CRC) = 24 bits.
        if estado == OK and bits == 0x18:
            return OK
        return ERROR

    # read_uid: la funcion que usa el resto del firmware.
    # Salidas: UID normalizado ("01:02:03:04" o de 7 bytes) o None si no hay
    #   tarjeta o la lectura salio mal. Nunca lanza por una tarjeta mal leida.
    # Duracion: sin tarjeta, ~25 ms como mucho (el timeout del chip); con
    #   tarjeta, unos pocos ms. No se llama desde una ISR.
    def read_uid(self):
        # Paso 1: hay alguna tarjeta?
        if self._request() != OK:
            return None
        # Paso 2: primeros 4 bytes del UID.
        estado, cl1 = self._anticoll(_PICC_SEL_CL1)
        if estado != OK:
            return None
        # UID simple de 4 bytes: ya esta.
        if cl1[0] != _PICC_CASCADE_TAG:
            return normalizar_uid(cl1[:4])
        # UID doble de 7 bytes: se selecciona el nivel 1 y se pide el 2.
        if self._select(_PICC_SEL_CL1, cl1) != OK:
            return None
        estado, cl2 = self._anticoll(_PICC_SEL_CL2)
        if estado != OK:
            return None
        # El 0x88 no es parte del UID: se toman 3 bytes del nivel 1 y 4 del 2.
        return normalizar_uid(cl1[1:4] + cl2[:4])


# crear: arma el bus SPI1 y el lector con los pines de config.py.
# Entradas: `cfg`, el modulo config (PIN_RFID_*, RFID_SPI_*).
# Salidas: un objeto MFRC522 listo para `read_uid()`.
# Errores: si los pines no son validos para SPI1, MicroPython lanza
#   ValueError; app.py lo captura y deja el nodo funcionando sin RFID.
# Ejemplo real: crear(cfg) usa SPI(1, 1 MHz, sck=GP10, mosi=GP11, miso=GP8),
#   CS en GP13 y RST en GP9.
def crear(cfg):
    from machine import SPI, Pin
    spi = SPI(cfg.RFID_SPI_ID, baudrate=cfg.RFID_SPI_BAUD, polarity=0, phase=0,
              sck=Pin(cfg.PIN_RFID_SCK), mosi=Pin(cfg.PIN_RFID_MOSI),
              miso=Pin(cfg.PIN_RFID_MISO))
    cs = Pin(cfg.PIN_RFID_CS, Pin.OUT, value=1)
    rst = Pin(cfg.PIN_RFID_RST, Pin.OUT, value=1)
    return MFRC522(spi, cs, rst)
