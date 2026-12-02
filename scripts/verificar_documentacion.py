# Verifica que la documentacion del firmware no cambio la logica y que esta
# completa. Solo usa la biblioteca estandar de Python.
#
# Uso, desde la raiz del proyecto:
#     .\.venv\Scripts\python.exe scripts\verificar_documentacion.py
#
# Comprueba cinco cosas:
#   1. Que el AST de cada modulo sea identico al de la foto tomada antes de
#      documentar (huella en HUELLAS).
#   2. Que el flujo de tokens sin comentarios tambien sea identico (prueba de
#      que no se toco ni un nombre, cadena, numero ni el orden del codigo).
#   3. Que no haya docstrings (comillas triples) en firmware/.
#   4. Que cada if/elif/else/for/while/try/except/finally tenga un comentario
#      # inmediatamente encima.
#   5. Que docs/firmware/<modulo>.md exista, tenga las secciones obligatorias y
#      nombre todas las funciones y constantes del modulo.
#
# Si algo falla, el proceso termina con codigo 1 y muestra el detalle.

import ast
import hashlib
import io
import re
import sys
import tokenize
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
FIRMWARE = RAIZ / "firmware"
DOCS = RAIZ / "docs" / "firmware"

# Huellas de la foto previa a la documentacion: (AST, tokens sin comentarios).
# Si el codigo cambia de verdad, estas huellas dejan de coincidir.
HUELLAS = {
    "actuators.py": ("80064f3e71e3eff0", "bb874a311724fc1a"),
    "app.py": ("29fafbd60eb14533", "a52b80b080455ece"),
    "clock.py": ("0fcac99766493313", "6286b17b9439022f"),
    "commands.py": ("cddb3ce9d09a26a5", "644f6d31fdcda866"),
    "config.py": ("69d8c96bfaea91e8", "45e025e008c2d759"),
    "control.py": ("84038697cbff3d1b", "87ffb21960e2aabb"),
    "inputs.py": ("4950290824b05f57", "01aaa9c1af717ec7"),
    "lcd_i2c.py": ("3ca330fd87e7aa5c", "01cc4715ca439130"),
    "main.py": ("ce100fe11e9a6101", "64db59ca06e2327f"),
    "microgrid.py": ("1f73439a33ed3dde", "e62000c9f4e089a8"),
    "mqtt_client.py": ("00db593364d90fa8", "86fb60a585cb2151"),
    "net.py": ("063f64ae5a27e62f", "717998e843d8ccad"),
    "network_runner.py": ("6335507b778e0d39", "e48163be941bab0f"),
    "sensors.py": ("41aa856cb6beeee3", "715c12ea7be6ab3f"),
    "storage.py": ("d06f0d0f358537aa", "1d9ddaa70fdcf55b"),
    "tasks.py": ("aa7fce1e12b9981a", "2e7b14b5a9164515"),
    "utils.py": ("f051db7ad5b4013c", "730ca94644530481"),
}

# Secciones que debe tener cada documento (se buscan como titulo ##).
SECCIONES = {
    "indice": r"^##\s*(?:\d+\.\s*)?(Índice|Indice|Contenido)",
    "analogia": r"^##\s*(?:\d+\.\s*)?Analog",
    "glosario": r"^##\s*(?:\d+\.\s*)?Glosario",
    "faq": r"^##\s*(?:\d+\.\s*)?Preguntas frecuentes",
    "flujo": r"^##\s*(?:\d+\.\s*)?Diagrama",
    "errores": r"^##\s*(?:\d+\.\s*)?(Errores|Casos l)",
}


def _huella_ast(fuente, nombre):
    # ast.dump sin atributos: no incluye lineas ni columnas, solo estructura.
    arbol = ast.parse(fuente, filename=nombre)
    return hashlib.sha256(ast.dump(arbol).encode()).hexdigest()[:16]


def _huella_tokens(fuente):
    # Tokeniza y descarta comentarios, saltos y codificacion: si el texto del
    # codigo cambia (aunque sea un espacio dentro de una cadena), cambia.
    fuera = {tokenize.COMMENT, tokenize.NL, tokenize.ENCODING}
    partes = [(tokenize.tok_name[t.type], t.string)
              for t in tokenize.generate_tokens(io.StringIO(fuente).readline)
              if t.type not in fuera]
    return hashlib.sha256(repr(partes).encode()).hexdigest()[:16]


def _docstrings(fuente, nombre):
    # Devuelve la lista de sitios donde hay un docstring o comillas triples.
    arbol = ast.parse(fuente, filename=nombre)
    malos = []
    if ast.get_docstring(arbol):
        malos.append("modulo")
    for nodo in ast.walk(arbol):
        if isinstance(nodo, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if ast.get_docstring(nodo):
                malos.append(nodo.name)
    if '"""' in fuente or "'''" in fuente:
        malos.append("comillas triples")
    return malos


def _simbolos(fuente):
    # Funciones (incluidos metodos) y constantes de modulo/clase.
    arbol = ast.parse(fuente)
    funciones = sorted({n.name for n in ast.walk(arbol)
                        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))})
    constantes = []

    def recoger(cuerpo, clase=None):
        for nodo in cuerpo:
            if isinstance(nodo, ast.Assign):
                for t in nodo.targets:
                    if isinstance(t, ast.Name):
                        constantes.append(t.id)
            elif isinstance(nodo, ast.ClassDef):
                recoger(nodo.body, nodo.name)

    recoger(arbol.body)
    return funciones, sorted(set(constantes))


def _ramas_sin_comentario(fuente):
    # Recorre tokens y detecta palabras clave al inicio de una sentencia.
    # Exige que la linea anterior no vacia empiece con #.
    lineas = fuente.splitlines()
    faltan = []
    previo = None
    profundidad = 0
    for tok in tokenize.generate_tokens(io.StringIO(fuente).readline):
        if tok.type in (tokenize.NL, tokenize.COMMENT, tokenize.ENCODING):
            continue
        if tok.type == tokenize.OP and tok.string in "([{":
            profundidad += 1
        elif tok.type == tokenize.OP and tok.string in ")]}":
            profundidad -= 1
        elif (profundidad == 0 and tok.type == tokenize.NAME
              and tok.string in ("if", "elif", "else", "for", "while", "try",
                                 "except", "finally")
              and (previo is None
                   or previo[0] in (tokenize.NEWLINE, tokenize.INDENT,
                                    tokenize.DEDENT)
                   or (previo[0] == tokenize.OP and previo[1] in (";", ":")))):
            i = tok.start[0] - 1
            j = i - 1
            while j >= 0 and not lineas[j].strip():
                j -= 1
            if j < 0 or not lineas[j].lstrip().startswith("#"):
                faltan.append("L%d %s" % (i + 1, lineas[i].strip()[:50]))
        previo = (tok.type, tok.string)
    return faltan


def main():
    print("=" * 70)
    print("VERIFICACION DE LA DOCUMENTACION DEL FIRMWARE")
    print("=" * 70)
    fallos = 0

    for nombre in sorted(HUELLAS):
        ruta = FIRMWARE / nombre
        if not ruta.exists():
            print("FALLA %-22s no existe" % nombre)
            fallos += 1
            continue
        fuente = ruta.read_text(encoding="utf-8")
        ast_ok, tok_ok = HUELLAS[nombre]
        problemas = []
        if _huella_ast(fuente, nombre) != ast_ok:
            problemas.append("AST distinto")
        if _huella_tokens(fuente) != tok_ok:
            problemas.append("tokens distintos")
        malos = _docstrings(fuente, nombre)
        if malos:
            problemas.append("docstrings: " + ", ".join(malos))
        sin_com = _ramas_sin_comentario(fuente)
        if sin_com:
            problemas.append("%d ramas sin comentario (%s)" %
                             (len(sin_com), ", ".join(sin_com[:3])))

        doc = DOCS / (ruta.stem + ".md")
        if not doc.exists():
            problemas.append("falta " + doc.name)
        else:
            texto = doc.read_text(encoding="utf-8")
            for clave, patron in SECCIONES.items():
                if not re.search(patron, texto, re.MULTILINE | re.IGNORECASE):
                    problemas.append("doc sin seccion " + clave)
            funciones, constantes = _simbolos(fuente)
            ausentes = [n for n in funciones + constantes if n not in texto]
            if ausentes:
                problemas.append("doc no nombra: " + ", ".join(ausentes[:5]))
        if "ANALOGIA" not in fuente:
            problemas.append("falta bloque ANALOGIA")
        if "GLOSARIO" not in fuente:
            problemas.append("falta bloque GLOSARIO")

        if problemas:
            print("FALLA %-22s %s" % (nombre, "; ".join(problemas)))
            fallos += 1
        else:
            print("OK    %-22s" % nombre)

    print("-" * 70)
    if fallos:
        print("Resultado: %d modulo(s) con pendientes" % fallos)
        return 1
    print("Resultado: 17/17 modulos OK, logica intacta y documentacion completa")
    return 0


if __name__ == "__main__":
    sys.exit(main())
