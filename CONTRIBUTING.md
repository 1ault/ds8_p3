# Contribuir al proyecto

Reglas para que el nodo siga cabiendo en la RAM de la Pico W y para que
cualquiera pueda leer el código sin contexto previo.

---

## 1. Regla de oro: sin docstrings

**Nunca** uses `"""..."""` como docstring de módulo, clase o función en
`firmware/`, `backend/`, `tests/` ni `scripts/`.

Los docstrings son cadenas que quedan en el bytecode y consumen RAM en la
Pico W. Toda la explicación va en **comentarios `#`**, que el compilador
descarta y no llegan a la placa.

```python
# Bien: comentario, no ocupa RAM
def potencia(pv, carga):
    # Devuelve el excedente solar en kW.
    return pv - carga
```

```python
# Mal: docstring, queda en el bytecode
def potencia(pv, carga):
    """Devuelve el excedente solar en kW."""
    return pv - carga
```

La prueba [`tests/test_estilo.py`](tests/test_estilo.py) falla si aparece un
docstring en esas carpetas.

> Quedan literales `"""..."""` en `scripts/` para JavaScript/SQL. No son
> docstrings y no se pueden borrar sin romper el código.

---

## 2. Constantes

- Todo pin, tiempo, límite, tópico o nombre de archivo va en
  [`firmware/config.py`](firmware/config.py).
- Usa `const()` para enteros, cadenas y flotantes; no crees globales
  innecesarios.
- Los tópicos calculados (`T_TELEMETRY = TOPIC_PREFIX + ...`) no pueden ser
  `const()`; se construyen una vez al importar.

## 3. RAM en la Pico

- Sin docstrings.
- Sin `hal.py`/`bus.py` extra: cada objeto o cola cuesta RAM.
- `gc.collect()` después de importar `App` (en `firmware/main.py`).
- Evita listas/diccionarios grandes en el bucle de control.

## 4. Pruebas

```powershell
.venv\Scripts\python -m pytest -q
```

Debe quedar en verde; la prueba de estilo incluida revisa los docstrings.

## 5. Secretos

- Nunca commitees `.env` ni `data/*.db`.
- Las claves reales viven en `entregables/.env`, que está ignorado.
- Si una clave estuvo en un commit público, rótala.

## 6. Antes de hacer commit

1. `pytest -q` en verde (incluye la prueba de estilo).
2. `python scripts\validar_circuito.py` cuando el diagrama incluya el relé.
3. `git status` sin `.env`, `.db`, `.venv` ni logs.
4. Mensaje de commit en español, claro y en una línea.
