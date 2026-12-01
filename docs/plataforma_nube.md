# Plataforma en la nube: ThingSpeak

ThingSpeak cumple dos funciones:

1. **Visualización en la nube:** un canal de 8 campos con gráficas históricas.
2. **Comandos nube → nodo:** la aplicación *TalkBack* encola órdenes que el
   backend recoge y publica por MQTT.

Sin claves configuradas, el sistema funciona igual en local; la nube es un
extra que se activa con variables de entorno.

---

## 1. Crear el canal

1. Entrar a <https://thingspeak.com> y crear una cuenta gratuita.
2. **Channels → New Channel** con estos 8 campos:

| Campo | Nombre | Unidad | Variable del backend |
|---|---|---|---|
| field1 | Solar | kW | `pv_kw` |
| field2 | Edificio | kW | `load_kw` |
| field3 | EV | kW | `charge_kw` |
| field4 | Red | kW | `grid_kw` |
| field5 | Temperatura | °C | `temp_c` |
| field6 | Energía sesión | kWh | `session_kwh` |
| field7 | Estado | código | `state_code` (0–4) |
| field8 | Límite red | kW | `grid_limit_kw` |

3. Guardar y copiar el **Channel ID** y la **Write API Key**.
4. Completar `.env`:

```ini
THINGSPEAK_CHANNEL=1234567
THINGSPEAK_WRITE_KEY=XXXXXXXXXXXXXXXX
THINGSPEAK_READ_KEY=YYYYYYYYYYYYYYYY
THINGSPEAK_INTERVAL_S=20
```

Al arrancar, el backend registra `ThingSpeak ACTIVA` y empieza a subir una
lectura cada 20 s. El plan gratuito permite una actualización cada 15 s; el
backend usa 20 s para no gastar la cuota.

---

## 2. Activar TalkBack

1. En el canal: **Apps → TalkBack → Add a TalkBack app**.
2. Copiar el **TalkBack ID** y la **API Key**.
3. Configurar:

```ini
THINGSPEAK_TALKBACK_ID=9876
THINGSPEAK_TALKBACK_KEY=ZZZZZZZZZZZZZZZZ
TALKBACK_INTERVAL_S=10
```

4. Escribir comandos en la cola de TalkBack con el mismo formato de la CLI:

| Texto en TalkBack | Comando resultante |
|---|---|
| `start` | inicia la sesión |
| `stop` | detiene la sesión |
| `estop` | parada de emergencia |
| `reset` | restablece una falla |
| `set_mode:eco` | modo solo solar |
| `set_limit:7.5` | límite de red |
| `demand_response:3.0` | límite temporal |
| `demand_response:off` | quita el límite |
| `history:5` | pide historial al nodo |
| `mute:on` | silencia el buzzer |

El backend consulta `execute.json` cada 10 s y ejecuta el comando por el mismo
camino auditado del panel: valida, registra, publica y espera ACK.

---

## 3. Comportamiento ante fallos

| Situación | Comportamiento |
|---|---|
| Sin claves | `activa = False`; todo funciona en local |
| ThingSpeak responde `0` | se cuenta como error y se registra el motivo |
| Timeout de red | error controlado; no bloquea el bucle de MQTT |
| Cuota agotada | se omiten envíos hasta el siguiente intervalo |
| TalkBack sin comandos | devuelve `None` y no pasa nada |

Todas las llamadas a la nube están dentro de `try/except` y devuelven `False`;
el panel muestra el bloque `nube` de `/api/estado` con enviados, errores y
último error.

---

## 4. Verificación rápida

1. Arrancar el backend y abrir <http://127.0.0.1:8000>.
2. En el panel, la píldora **ThingSpeak** debe decir `activa` y subir el
   contador de envíos.
3. En el canal, ver los 8 campos actualizándose cada 20 s.
4. En TalkBack, escribir `set_mode:eco`; en ≤ 10 s debe aparecer el comando
   con origen `thingspeak` en la tabla de comandos y el nodo cambiar de modo.
5. En `data/evcharge.db`, `SELECT * FROM comandos ORDER BY ts_envio DESC;`
   debe mostrar el comando con `origen='thingspeak'`.

---

## 5. Seguridad de las claves

- El `.env` con las claves **no se versiona** (`.gitignore`); la plantilla
  pública es [`.env.example`](../.env.example).
- Si las claves estuvieron en un commit público, **rótalas** en ThingSpeak
  (Write, Read y TalkBack) y actualiza `.env`.
- No publiques capturas con la Write Key visible.
- Para producción, usa un canal privado y restringe quién puede escribir en
  TalkBack.
