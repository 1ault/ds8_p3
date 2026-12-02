# Copia este archivo como secretos.py (en esta misma carpeta) y pon la misma
# clave que CMD_KEY en el .env del backend. secretos.py no se sube a GitHub.
#
# Para generar una clave nueva:
#     python -c "import secrets; print(secrets.token_hex(32))"
CMD_KEY = "pon-aqui-la-clave"

# CA propia del broker local (modo hibrido). No hace falta escribirla a mano:
# el backend la pone aqui al arrancar (o con `python -m backend.certificados`).
# Vacia = la Pico no prueba el broker local y va directo a HiveMQ.
MQTT_CA_LOCAL = ""
