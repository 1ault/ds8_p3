# ---------------------------------------------------------------------------
# Configuracion comun de pytest
# ---------------------------------------------------------------------------
#
# pytest carga este archivo antes de las pruebas. No contiene tests: solo
# prepara el entorno para que los imports funcionen.
#
# El firmware usa imports de primer nivel, por ejemplo:
#     import config as cfg
#     import microgrid as mg
#
# Esos archivos viven en firmware/, no en la raiz. Sin agregar firmware/ al
# sys.path, pytest buscaria `config` y `microgrid` en la raiz y fallaria.
#
# RAIZ = .../iot_sem
# RAIZ / "firmware" = .../iot_sem/firmware
# Se insertan al principio para que tengan prioridad sobre otros paquetes.

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]

for ruta in (RAIZ, RAIZ / "firmware"):
    if str(ruta) not in sys.path:
        sys.path.insert(0, str(ruta))
