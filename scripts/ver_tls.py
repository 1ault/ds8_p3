# Comprueba que la conexion con el broker MQTT va cifrada (TLS).
#
# Hace lo mismo que la Pico al conectarse: abre el puerto 8883, hace el
# saludo TLS, valida el certificado y muestra con quien se hablo.
#
# Uso, desde la raiz del proyecto:
#     .venv\Scripts\python scripts\ver_tls.py
#     .venv\Scripts\python scripts\ver_tls.py otro.broker.com 8883
#     .venv\Scripts\python scripts\ver_tls.py localhost 8884 data\certs\ca.crt
# El tercer argumento es la CA con la que se valida (la propia del broker
# local). Sin el, se usan las CA del sistema, como con HiveMQ.

import socket
import ssl
import sys

HOST = sys.argv[1] if len(sys.argv) > 1 else "broker.hivemq.com"
PUERTO = int(sys.argv[2]) if len(sys.argv) > 2 else 8883
CA = sys.argv[3] if len(sys.argv) > 3 else None


def main():
    # Mismas reglas que la Pico: el certificado tiene que estar firmado por
    # una autoridad de confianza y ser de este nombre de host.
    contexto = ssl.create_default_context(cafile=CA)
    try:
        with socket.create_connection((HOST, PUERTO), timeout=10) as tcp:
            with contexto.wrap_socket(tcp, server_hostname=HOST) as tls:
                cert = tls.getpeercert()
                version, cifrado = tls.version(), tls.cipher()[0]
    except ssl.SSLCertVerificationError as exc:
        print("RECHAZADO: el certificado no es valido (%s)" % exc.verify_message)
        return 1
    except OSError as exc:
        print("No se pudo conectar a %s:%d (%s)" % (HOST, PUERTO, exc))
        return 1

    emisor = dict(campo[0] for campo in cert["issuer"])
    print("Broker:       %s:%d" % (HOST, PUERTO))
    print("Cifrado:      SI, %s (%s)" % (version, cifrado))
    print("Certificado:  valido para %s" % HOST)
    print("Firmado por:  %s" % emisor.get("organizationName", emisor.get("commonName")))
    print("Vence:        %s" % cert["notAfter"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
