# Regla del proyecto: NINGUN modulo, clase o funcion puede tener docstring.
# Los docstrings son cadenas que quedan en el bytecode y consumen RAM en la
# Pico W. Toda la explicacion va en comentarios # (que el compilador descarta).

import ast
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
CARPETAS = ("firmware", "backend", "tests", "scripts")


def _docstrings(ruta):
    arbol = ast.parse(ruta.read_text(encoding="utf-8"))
    encontrados = []
    for nodo in ast.walk(arbol):
        if isinstance(nodo, (ast.Module, ast.ClassDef, ast.FunctionDef,
                             ast.AsyncFunctionDef)):
            if ast.get_docstring(nodo, clean=False) is not None:
                nombre = getattr(nodo, "name", "<module>")
                encontrados.append("%s:%s" % (ruta, nombre))
    return encontrados


def test_sin_docstrings():
    malos = []
    for carpeta in CARPETAS:
        for ruta in sorted((RAIZ / carpeta).rglob("*.py")):
            if "__pycache__" in ruta.parts:
                continue
            malos.extend(_docstrings(ruta))
    assert not malos, "hay docstrings (deben ser comentarios #): " + ", ".join(malos)
