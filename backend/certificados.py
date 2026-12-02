# Certificados del broker local (TLS sin depender de internet).
#
# El broker de HiveMQ tiene un certificado firmado por Amazon. El broker local
# no puede tener uno de una autoridad publica, asi que se crea una autoridad
# PROPIA (CA) en esta computadora y con ella se firma el certificado del
# broker. La Pico lleva la CA propia (en firmware/secretos.py) y asi valida
# que del otro lado esta nuestro broker y no otro.
#
#   data/certs/ca.key       clave de la CA            (secreta, no sale de aqui)
#   data/certs/ca.crt       certificado de la CA      (el que va en la Pico)
#   data/certs/broker.key   clave del broker          (secreta)
#   data/certs/broker.crt   certificado del broker, valido para localhost,
#                           127.0.0.1 y host.wokwi.internal (el nombre con el
#                           que la Pico de Wokwi llega a esta computadora)
#
# Los certificados valen desde 2020 hasta 2045. Desde 2020 a proposito: la
# Pico arranca creyendo que es 2021, asi que puede validarlos aunque todavia
# no haya podido poner la hora (por ejemplo, sin internet).
#
# Se generan con `openssl`, que viene con Git para Windows. Uso:
#     .venv\Scripts\python -m backend.certificados
# Crea los archivos si faltan y escribe MQTT_CA_LOCAL en firmware/secretos.py.

from __future__ import annotations

import re
import shutil
import ssl
import subprocess
import sys
from pathlib import Path

from .config import RAIZ

CARPETA = RAIZ / "data" / "certs"
SECRETOS = RAIZ / "firmware" / "secretos.py"
NOMBRES = ("localhost", "host.wokwi.internal")
DESDE, HASTA = "20200101000000Z", "20450101000000Z"


def buscar_openssl() -> str | None:
    # openssl suele no estar en el PATH de Windows, pero Git lo trae.
    for candidato in (shutil.which("openssl"),
                      r"C:\Program Files\Git\usr\bin\openssl.exe",
                      r"C:\Program Files\Git\mingw64\bin\openssl.exe"):
        if candidato and Path(candidato).exists():
            return candidato
    return None


def existen(carpeta: Path = CARPETA) -> bool:
    return all((carpeta / n).exists() for n in ("ca.crt", "broker.crt", "broker.key"))


def generar(carpeta: Path = CARPETA) -> None:
    openssl = buscar_openssl()
    if not openssl:
        raise RuntimeError("no se encontro openssl (instala Git para Windows)")
    carpeta.mkdir(parents=True, exist_ok=True)

    def correr(*args):
        subprocess.run([openssl, *args], check=True, capture_output=True, cwd=carpeta)

    # 1) La autoridad propia.
    correr("req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", "ca.key",
           "-out", "ca.crt", "-subj", "/CN=EV SmartCharge CA local",
           "-not_before", DESDE, "-not_after", HASTA,
           "-addext", "basicConstraints=critical,CA:TRUE",
           "-addext", "keyUsage=critical,keyCertSign,cRLSign")
    # 2) El pedido de certificado del broker.
    correr("req", "-newkey", "rsa:2048", "-nodes", "-keyout", "broker.key",
           "-out", "broker.csr", "-subj", "/CN=broker local EV SmartCharge")
    # 3) La CA firma el certificado del broker, con los nombres validos.
    alt = ",".join(["DNS:%s" % n for n in NOMBRES] + ["IP:127.0.0.1"])
    (carpeta / "broker.ext").write_text(
        "basicConstraints=CA:FALSE\nkeyUsage=digitalSignature,keyEncipherment\n"
        "extendedKeyUsage=serverAuth\nsubjectAltName=%s\n" % alt)
    correr("x509", "-req", "-in", "broker.csr", "-CA", "ca.crt", "-CAkey", "ca.key",
           "-CAcreateserial", "-out", "broker.crt", "-extfile", "broker.ext",
           "-not_before", DESDE, "-not_after", HASTA, "-sha256")
    for sobra in ("broker.csr", "broker.ext", "ca.srl"):
        (carpeta / sobra).unlink(missing_ok=True)


def ca_base64(carpeta: Path = CARPETA) -> str:
    # El cuerpo de un PEM ya es el certificado DER en base64: es justo el
    # formato que usa la Pico (igual que MQTT_CA en config.py).
    pem = (carpeta / "ca.crt").read_text()
    return "".join(l for l in pem.splitlines() if l and not l.startswith("-----"))


def escribir_en_secretos(b64: str, ruta: Path = SECRETOS) -> bool:
    # Agrega o reemplaza MQTT_CA_LOCAL en firmware/secretos.py. Devuelve False
    # si secretos.py no existe (hay que crearlo primero desde el ejemplo).
    if not ruta.exists():
        return False
    texto = ruta.read_text(encoding="utf-8")
    linea = 'MQTT_CA_LOCAL = "%s"' % b64
    # Ya estaba igual: no se toca el archivo.
    if linea in texto.splitlines():
        return True
    if re.search(r"^MQTT_CA_LOCAL\s*=.*$", texto, re.M):
        texto = re.sub(r"^MQTT_CA_LOCAL\s*=.*$", linea, texto, flags=re.M)
    else:
        texto = texto.rstrip("\n") + (
            "\n\n# CA propia del broker local (la genera `python -m backend.certificados`).\n"
            + linea + "\n")
    ruta.write_text(texto, encoding="utf-8")
    return True


def contexto_servidor(carpeta: Path = CARPETA) -> ssl.SSLContext:
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(carpeta / "broker.crt", carpeta / "broker.key")
    return ctx


def main() -> int:
    if existen():
        print("Los certificados ya existen en %s" % CARPETA)
    else:
        generar()
        print("Certificados creados en %s" % CARPETA)
    if escribir_en_secretos(ca_base64()):
        print("MQTT_CA_LOCAL escrito en firmware/secretos.py. Vuelve a subir el firmware.")
    else:
        print("Falta firmware/secretos.py: copialo desde secretos.example.py y vuelve a correr esto.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
