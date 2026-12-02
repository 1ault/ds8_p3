# Arma la carpeta entregables/ con lo que pide el enunciado (seccion 4).
#
# Toma el estado ACTUAL del repositorio (incluye cambios sin commit) y genera:
#
#   entregables/
#   ├── codigo_fuente_ds8_p3.zip          codigo, README, requirements, SQL y docs
#   ├── Wokwi_EV_SmartCharge_PicoW.zip    el que genera Wokwi (se descarga aparte;
#   │                                     aqui solo se revisa que este al dia)
#   ├── informe.pdf                       copia de docs/latex/informe.pdf
#   ├── diagramas/                        arquitectura, flujo de datos, FSM y modelo
#   ├── capturas/                         circuito, panel, CLI y ThingSpeak
#   ├── sql/                              schema.sql y consultas.sql
#   └── requirements.txt
#
# El .env (claves reales) NO se toca: se copia a mano y nunca va a GitHub.
#
# Uso:
#     python scripts/armar_entregables.py
import shutil
import subprocess
import zipfile
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DESTINO = RAIZ / "entregables"

# Carpetas y archivos que no son parte de la entrega aunque git no los ignore
# (trabajo temporal de herramientas, bases de prueba, stubs del editor).
EXCLUIR = (".doc_work/", "typings/", "probe_test.db", "pyrightconfig.json",
           "brief.md", "entregables/", ".zip_diagram.json", "tmp", "data/certs/")

# Lo que NUNCA puede ir en el ZIP: claves y secretos. Si alguno aparece (por
# ejemplo porque alguien lo saco del .gitignore), el script se detiene.
SECRETOS = (".env", "secretos.py", ".key")


def es_secreto(rel):
    nombre = rel.rsplit("/", 1)[-1]
    return nombre == ".env" or nombre == "secretos.py" or nombre.endswith(".key")


def archivos_del_repo():
    # Archivos versionados + nuevos no ignorados, tal como estan en disco.
    salida = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=RAIZ, capture_output=True, text=True, encoding="utf-8", check=True,
    ).stdout.splitlines()
    rutas = []
    for rel in salida:
        if rel.startswith(EXCLUIR) or rel in EXCLUIR:
            continue
        if (RAIZ / rel).is_file():
            rutas.append(rel)
    peligrosos = [r for r in rutas if es_secreto(r)]
    if peligrosos:
        raise SystemExit("ALTO: hay secretos que irian en el ZIP: %s" % ", ".join(peligrosos))
    return sorted(rutas)


def zip_codigo():
    destino = DESTINO / "codigo_fuente_ds8_p3.zip"
    rutas = archivos_del_repo()
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as z:
        for rel in rutas:
            z.write(RAIZ / rel, "ds8_p3/" + rel)
    return destino, len(rutas)


def revisar_zip_wokwi():
    # El enunciado pide el ZIP *generado por Wokwi* (SAVE > Download project
    # ZIP del proyecto ds8_p3), asi que aqui no se fabrica: solo se revisa que
    # exista y que sea mas nuevo que el firmware y el diagrama.
    zipw = DESTINO / "Wokwi_EV_SmartCharge_PicoW.zip"
    if not zipw.exists():
        return "FALTA: descargarlo de Wokwi (SAVE > Download project ZIP)"
    fw = RAIZ / "firmware"
    fuentes = list(fw.glob("*.py")) + [fw / "diagram.json"]
    mas_nuevo = max(p.stat().st_mtime for p in fuentes)
    if zipw.stat().st_mtime < mas_nuevo:
        return "DESACTUALIZADO: el firmware o el diagrama cambiaron despues"
    with zipfile.ZipFile(zipw) as z:
        return "ok (%d archivos)" % len(z.namelist())


def copiar_carpeta(origen, nombre, patron="*"):
    destino = DESTINO / nombre
    if destino.exists():
        shutil.rmtree(destino)
    destino.mkdir(parents=True)
    n = 0
    for ruta in sorted(origen.glob(patron)):
        if ruta.is_file():
            shutil.copy2(ruta, destino / ruta.name)
            n += 1
    return n


def main():
    DESTINO.mkdir(exist_ok=True)
    zc, nc = zip_codigo()
    estado_wokwi = revisar_zip_wokwi()
    shutil.copy2(RAIZ / "docs" / "latex" / "informe.pdf", DESTINO / "informe.pdf")
    shutil.copy2(RAIZ / "requirements.txt", DESTINO / "requirements.txt")
    nd = copiar_carpeta(RAIZ / "docs" / "img", "diagramas", "*.png")
    nd += len([shutil.copy2(p, DESTINO / "diagramas" / p.name)
               for p in sorted((RAIZ / "docs" / "diagramas").glob("*.pdf"))])
    ncap = copiar_carpeta(RAIZ / "docs" / "capturas", "capturas", "*.png")
    nsql = copiar_carpeta(RAIZ / "sql", "sql", "*.sql")

    print("entregables/ listo:")
    print("  %-34s %d archivos" % (zc.name, nc))
    print("  %-34s %s" % ("Wokwi_EV_SmartCharge_PicoW.zip", estado_wokwi))
    print("  %-34s" % "informe.pdf")
    print("  %-34s %d archivos" % ("diagramas/", nd))
    print("  %-34s %d archivos" % ("capturas/", ncap))
    print("  %-34s %d archivos" % ("sql/", nsql))
    print("  %-34s" % "requirements.txt")
    env = DESTINO / ".env"
    print("  .env %s" % ("presente (no se versiona)" if env.exists()
                         else "FALTA: copiarlo a mano"))


if __name__ == "__main__":
    main()
