# ---------------------------------------------------------------------------
# Prueba de estilo: el proyecto NO permite docstrings.
# ---------------------------------------------------------------------------
#
# QUE ES UN DOCSTRING
# -------------------
# Un docstring es una cadena que aparece como PRIMERA instruccion dentro de un
# modulo, una clase o una funcion. Python la guarda en el atributo __doc__.
#
#     def potencia(pv, carga):
#         """Devuelve el excedente solar."""   <-- esto es un docstring
#         return pv - carga
#
# No es lo mismo que un comentario:
#
#     def potencia(pv, carga):
#         # Devuelve el excedente solar.       <-- esto es un comentario
#         return pv - carga
#
# POR QUE SE PROHIBE
# ------------------
# En MicroPython (la Pico W), el texto del docstring queda como una constante
# de cadena dentro del bytecode. Eso ocupa RAM. Los comentarios # los elimina
# el compilador y no llegan a la placa. Por eso toda la explicacion va con #.
#
# QUE ES AST
# ----------
# AST significa "Abstract Syntax Tree" (arbol de sintaxis abstracta).
# Python lee el texto del archivo y lo convierte en un arbol de objetos que
# representan la estructura del programa:
#
#     archivo .py
#         |
#         v
#     ast.parse(texto)
#         |
#         v
#     Module
#       ├── FunctionDef (def potencia)
#       │     └── Return
#       └── ClassDef (class Cargador)
#             └── FunctionDef (def estado)
#
# ast.parse() NO ejecuta el archivo: solo lo analiza. Por eso es seguro usarlo
# para revisar el codigo sin encender la Pico ni importar `machine`.
#
# QUE HACE ESTE ARCHIVO
# ---------------------
# 1. Recorre los .py de firmware/, backend/, tests/ y scripts/.
# 2. Convierte cada archivo en un AST.
# 3. Busca nodos Module, ClassDef, FunctionDef y AsyncFunctionDef.
# 4. Pregunta si el primer statement de cada uno es un docstring.
# 5. Si encuentra alguno, falla la prueba y muestra "archivo:nombre".
#
# "%s" Y EL FORMATEO
# ------------------
# Python tiene varias formas de armar cadenas. Esta:
#
#     "%s:%s" % (ruta, nombre)
#
# significa: reemplaza el primer %s por `ruta`, el segundo %s por `nombre`, y
# devuelve una sola cadena. Ejemplo:
#
#     "tests/test_estilo.py:test_sin_docstrings"
#
# %s convierte a texto; %d seria entero y %.2f un flotante con 2 decimales.
# Es el formato clasico de Python; hoy tambien se usaria f"{ruta}:{nombre}".
#
# OJO CON LOS TRIPLE QUOTES
# -------------------------
# No todo """...""" es un docstring. Un literal de JavaScript o SQL dentro de
# una funcion NO es docstring; ast.get_docstring solo mira la primera
# instruccion de modulo/clase/funcion. Por eso los scripts con literales JS/SQL
# pasan esta prueba.

import ast
from pathlib import Path


# __file__ es la ruta de este archivo.
# .resolve() la vuelve absoluta.
# .parents[0] es tests/; .parents[1] es la raiz del proyecto.
RAIZ = Path(__file__).resolve().parents[1]

# Carpetas que se revisan. tests/ se revisa a si misma: esta prueba tampoco
# puede tener docstring.
CARPETAS = ("firmware", "backend", "tests", "scripts")


def _docstrings_de_archivo(ruta):
    # Lee el archivo como UTF-8 (tildes y eñes incluidas).
    texto = ruta.read_text(encoding="utf-8")

    # Convierte el texto en un arbol de sintaxis. Si el archivo tiene un error
    # de sintaxis, ast.parse lanza SyntaxError y pytest marca esta prueba como
    # fallida; eso tambien es util.
    arbol = ast.parse(texto)

    encontrados = []

    # ast.walk recorre el arbol completo: el Module, sus clases, sus funciones
    # y los statements internos. No importa la profundidad.
    for nodo in ast.walk(arbol):
        # Solo interesan los nodos que PUEDEN tener docstring.
        # - Module: el archivo completo.
        # - ClassDef: una clase.
        # - FunctionDef: una funcion normal.
        # - AsyncFunctionDef: una funcion `async def`.
        if isinstance(nodo, (ast.Module, ast.ClassDef, ast.FunctionDef,
                             ast.AsyncFunctionDef)):
            # get_docstring devuelve el texto si el primer statement es una
            # cadena; devuelve None si no lo es.
            #
            # clean=False conserva la indentacion original. Aqui solo interesa
            # saber si existe o no, no como esta escrita.
            if ast.get_docstring(nodo, clean=False) is not None:
                # Module no tiene atributo `name`; por eso el tercer argumento
                # de getattr: si no existe, usa "<module>".
                nombre = getattr(nodo, "name", "<module>")

                # Guarda "ruta:nombre" para poder decir donde esta el fallo.
                encontrados.append("%s:%s" % (ruta, nombre))

    return encontrados


def test_sin_docstrings():
    # pytest descubre automaticamente las funciones que empiezan con test_.
    # Esta no necesita fixtures: solo recorre archivos.
    malos = []

    for carpeta in CARPETAS:
        # rglob("*.py") busca recursivamente en la carpeta y sus subcarpetas.
        # sorted() hace el orden estable para que el mensaje sea repetible.
        for ruta in sorted((RAIZ / carpeta).rglob("*.py")):
            # __pycache__ contiene .pyc compilados, no fuente; se ignora.
            if "__pycache__" in ruta.parts:
                continue

            # extend agrega todos los elementos de la lista devuelta.
            malos.extend(_docstrings_de_archivo(ruta))

    # Si `malos` esta vacio, la prueba pasa.
    # Si tiene elementos, el mensaje muestra todos los "archivo:nombre".
    assert not malos, "hay docstrings (deben ser comentarios #): " + ", ".join(malos)
