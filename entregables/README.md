# Entregables

Esta carpeta es la "mochila" que se sube a Teams. Vive solo en tu computadora:
el `.gitignore` la ignora completa y lo único que llega a GitHub es este
README, para que quien clone el repositorio sepa qué va aquí y cómo se arma.

## Qué pide el enunciado

La sección 4 del [enunciado](../docs/proyecto-final_DS8.pdf) pide entregar el
código fuente (en GitHub y en Teams) con su README, el `requirements.txt`, los
scripts SQL, el diagrama de la arquitectura, capturas del circuito y el ZIP
del proyecto generado por Wokwi. Además pide documentar la arquitectura IoT,
el flujo de datos y la configuración de la nube, y la sustentación oral.

Con eso en mente, esto es lo que debería haber en la carpeta al momento de
entregar:

| Archivo o carpeta | Qué es |
|---|---|
| `codigo_fuente_ds8_p3.zip` | el repositorio completo tal como está en tu disco: firmware, backend, SQL, pruebas, scripts y documentación |
| `Wokwi_EV_SmartCharge_PicoW.zip` | el ZIP que genera el propio Wokwi desde el proyecto [ds8_p3](https://wokwi.com/projects/481987577531457537) |
| `informe.pdf` | el informe técnico, con arquitectura, flujo de datos, nube y capturas |
| `diagramas/` | arquitectura, flujo de datos, máquina de estados y modelo de datos, en PNG y PDF |
| `capturas/` | el circuito, el panel web, la CLI y ThingSpeak |
| `sql/` | `schema.sql` y `consultas.sql` |
| `requirements.txt` | las dependencias del backend |
| `.env` | las claves reales de ThingSpeak; **solo para Teams, nunca para GitHub** |

## Cómo se arma

Casi todo lo junta un script. Lo ideal es correrlo justo antes de subir, para
que tome la última versión de todo:

```powershell
.venv\Scripts\python scripts\armar_entregables.py
```

El script comprime el repositorio, copia el informe, los diagramas, las
capturas y el SQL, y al final te dice si falta algo. Hay dos cosas que no
hace a propósito:

- **El ZIP de Wokwi.** El enunciado pide el ZIP *generado por Wokwi*, así que
  no tiene sentido fabricarlo. Se descarga desde el proyecto ds8_p3 con
  **SAVE → Download project ZIP** y se guarda aquí con el nombre de la tabla.
  El script solo revisa que exista y que no sea más viejo que el firmware.
- **El `.env`.** Las claves se copian a mano desde ThingSpeak (Channel → API
  Keys, y la de TalkBack). Nunca se pegan en un archivo versionado ni en un
  commit; si alguna vez quedaron expuestas, conviene rotarlas antes de
  entregar.

Si cambiaste el informe, recompílalo antes de armar la carpeta:

```powershell
.venv\Scripts\python scripts\compilar_docs.py
```

## Antes de subir

Vale la pena darle una última mirada a estas cosas:

- que el ZIP de Wokwi sea del circuito y el firmware finales (el script avisa
  si quedó desactualizado);
- que `informe.pdf` esté recompilado y muestre el circuito actual;
- que el `.env` tenga las claves vigentes;
- y que el `.env` no aparezca en `git status`.
