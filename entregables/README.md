# Entregables (carpeta local)

Esta carpeta reúne lo que se entrega por Teams. **No se versiona** en GitHub,
salvo este README: `.gitignore` ignora `entregables/*` y deja pasar solo este
archivo.

| Archivo | Contenido | ¿Se sube a GitHub? |
|---|---|---|
| `.env` | claves reales de ThingSpeak (canal y TalkBack) | no |
| `Wokwi_EV_SmartCharge_PicoW.zip` | los 11 `.py` + `diagram.json` para Wokwi | no |
| `../docs/latex/informe.pdf` | informe final | sí (está en `docs/`) |

## Cómo regenerar

- **ZIP de Wokwi**: `python scripts/descargar_zip_wokwi.py` (si el proyecto
  está publicado) o comprime `firmware/*.py` + `firmware/diagram.json` con el
  nombre de arriba.
- **Informe**: `python scripts/compilar_docs.py`.
- **Claves**: se copian de ThingSpeak → Channel → API Keys y TalkBack. Nunca
  se pegan en un archivo versionado ni en un commit.

## Checklist antes de entregar

- [ ] `.env` con las claves vigentes (rotadas si estuvieron expuestas).
- [ ] ZIP con el `diagram.json` actualizado.
- [ ] `docs/latex/informe.pdf` recompilado con la captura del circuito nueva.
- [ ] `git status` limpio y sin `.env` en el índice.
