# Compila los diagramas TikZ (PDF + PNG) y el informe LaTeX.
#
# Uso:
#     python scripts/compilar_docs.py            # diagramas + informe
#     python scripts/compilar_docs.py --diagramas
import subprocess
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[1]
DIAG = RAIZ / "docs" / "diagramas"
IMG = RAIZ / "docs" / "img"
LATEX = RAIZ / "docs" / "latex"


def pdflatex(carpeta: Path, archivo: str, veces=1):
    for _ in range(veces):
        r = subprocess.run(["pdflatex", "-interaction=nonstopmode", "-halt-on-error", archivo],
                           cwd=carpeta, capture_output=True, text=True, encoding="utf-8",
                           errors="replace")
        if r.returncode != 0:
            sys.stdout.buffer.write(r.stdout[-3000:].encode("utf-8", "replace"))
            raise SystemExit("fallo pdflatex en %s" % archivo)


def diagramas():
    import pymupdf

    IMG.mkdir(parents=True, exist_ok=True)
    for tex in sorted(DIAG.glob("*.tex")):
        if tex.stem == "estilo":
            continue
        pdflatex(DIAG, tex.name)
        doc = pymupdf.open(DIAG / (tex.stem + ".pdf"))
        doc[0].get_pixmap(dpi=200).save(IMG / (tex.stem + ".png"))
        print("diagrama", tex.stem, "-> docs/img/%s.png" % tex.stem)
    for ext in ("aux", "log"):
        for f in DIAG.glob("*." + ext):
            f.unlink()


def informe():
    pdflatex(LATEX, "informe.tex", veces=3)
    print("informe -> docs/latex/informe.pdf")


if __name__ == "__main__":
    diagramas()
    if "--diagramas" not in sys.argv:
        informe()
