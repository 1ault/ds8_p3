# Seguridad: qué se puede cerrar ahora y qué no

El proyecto es un **prototipo académico**. No es un cargador certificado ni un
servicio de pago. Esta página separa lo que se puede endurecer en la entrega
de lo que sería otro proyecto.

---

## 1. Estado actual y decisión

| Tema | Estado | Decisión |
|---|---|---|
| Panel sin autenticación | ✅ corregido de forma opcional | Basic auth si `PANEL_PASSWORD` está definido |
| Broker público de HiveMQ | ✅ recomendado para el curso | `broker.hivemq.com:1883`; es el que usa `p2` y no pide cuenta |
| Backend MQTT sin TLS | ✅ soporte agregado | `MQTT_TLS=1` + `MQTT_PORT=8883` |
| Firmware MQTT sin TLS | ❌ pendiente | el cliente propio solo habla TCP plano; TLS es fase 2 |
| Claves de ThingSpeak | ⚠️ rotar | si alguna estuvo en un commit o captura |
| RFID, pago, OCPP 1.6J/2.0.1 | ❌ fuera de alcance | no es un extra: es otro backend y otro contrato |
| OTA firmada | ❌ fuera de alcance | requiere bootloader, verificación y gestión de claves |

---

## 2. Panel con usuario y clave

En `.env`:

```dotenv
PANEL_USER=admin
PANEL_PASSWORD=una-clave-larga-y-unica
```

Al reiniciar el backend, todas las rutas (`/`, `/api/*`, `/static`, `/api/stream`)
piden autenticación Basic. Sin `PANEL_PASSWORD`, el panel queda abierto y el
backend escribe una advertencia; eso solo es aceptable en `127.0.0.1`.

Verificación:

```powershell
# sin credenciales -> 401
curl.exe -i http://127.0.0.1:8000/api/estado

# con credenciales -> 200
curl.exe -u admin:una-clave-larga-y-unica http://127.0.0.1:8000/api/estado
```

El panel sigue escuchando en `WEB_HOST=127.0.0.1`; no lo cambies a `0.0.0.0`
sin poner un proxy con TLS y auth delante.

---

## 3. Broker público (recomendado) y privado (opcional)

Para esta entrega se usa el **broker público de HiveMQ**:

```dotenv
MQTT_HOST=broker.hivemq.com
MQTT_PORT=1883
MQTT_TLS=0
```

No pide usuario ni clave, funciona desde Wokwi web y es el mismo de `p2`.
La contra es que el tópico es público: **no publiques datos reales** y no lo
presentes como un entorno de producción.

Si más adelante se quiere cerrar, el backend ya soporta TLS y usuario; el
firmware todavía no. Los pasos siguientes son opcionales.

### 3.1 Mosquitto local (opcional)

Para la demo desde **VS Code / Wokwi local**, que sí puede llegar a tu red:

```conf
# mosquitto.conf
listener 8883
allow_anonymous false
password_file C:\mosquitto\passwd
cafile   C:\mosquitto\certs\ca.crt
certfile C:\mosquitto\certs\server.crt
keyfile  C:\mosquitto\certs\server.key
```

```powershell
mosquitto_passwd -c C:\mosquitto\passwd ev01
mosquitto -c C:\mosquitto\mosquitto.conf -v
```

En el backend:

```dotenv
MQTT_HOST=127.0.0.1
MQTT_PORT=8883
MQTT_TLS=1
MQTT_CA_CERT=C:\mosquitto\certs\ca.crt
MQTT_USER=ev01
MQTT_PASSWORD=la-clave-del-nodo
```

El backend ya usa `tls_set()` y `username_pw_set()`; no hay que cambiar código.

### 3.2 Limitación del firmware

`firmware/mqtt_client.py` es un cliente MQTT 3.1.1 propio sobre `asyncio`
streams. **Todavía no implementa TLS.** Para un broker con TLS hay dos caminos:

1. **Fase 2**: agregar `ssl` al cliente (contexto, `server_hostname`, CA) y
   probar en Wokwi/VS Code; consume RAM y hay que validar el handshake en la
   Pico W.
2. **Demo**: usar Wokwi VS Code con Mosquitto local sin TLS pero con
   usuario/clave y red local; el tráfico no sale a Internet. Es mejor que el
   broker público, pero no es cifrado.

Wokwi **web** no puede llegar a `127.0.0.1`; para esa demo se necesita un
broker en la nube (HiveMQ Cloud/EMQX) con TLS y credenciales, o mantener
HiveMQ público **solo como demo** y decirlo en la sustentación.

---

## 4. Qué queda fuera de alcance y por qué

- **OCPP 1.6J / 2.0.1**: no es una librería que se instala; es un protocolo de
  mensajería con estados, autorización, transacciones y un backend OCPP. El
  proyecto usa MQTT propio para telemetría/comandos, no OCPP.
- **RFID y pago**: requieren lector, tarjetas, autorización y facturación;
  el pago con tarjeta añade PCI-DSS y un proveedor.
- **OTA firmada**: requiere bootloader, firma, verificación y rotación de
  claves; en MicroPython no es un `pip install`.
- **Certificación eléctrica**: RCD/GFCI, contactor, aislamiento, Control Pilot
  y ensayos de seguridad son obligatorios en un cargador real; el proyecto es
  una simulación.

Si el profesor pregunta, la respuesta corta es:

> “El prototipo demuestra control, monitoreo y gestión energética. La
> seguridad de red se endureció con auth de panel y soporte TLS del backend;
> el firmware TLS, OCPP, pago y OTA firmada quedan fuera del alcance de esta
> entrega y se documentan como trabajo futuro.”

---

## 5. Checklist de seguridad para la entrega

- [ ] `PANEL_PASSWORD` definido y distinto de `admin`.
- [ ] `WEB_HOST=127.0.0.1` (no `0.0.0.0`).
- [ ] Broker público de HiveMQ declarado como demo (o privado si se opta por TLS).
- [ ] `MQTT_TLS=1` y `MQTT_CA_CERT` solo si se usa un broker privado con TLS.
- [ ] Claves de ThingSpeak rotadas y fuera de capturas/commits.
- [ ] `.env` y `data/*.db` fuera de Git (`git status` limpio).
- [ ] No mostrar la Write Key en la sustentación.
