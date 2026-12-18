# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.valoracion.parser
#
#  Entorno aparte para spaCy, en CPU. Así el módulo no agrega ni cambia
#  dependencias en el entorno de EmoParse.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import venv
from pathlib import Path

from emoparse.valoracion import sintaxis
from emoparse.valoracion.sintaxis import Grafo

ENTORNO = Path.home() / ".local/share/emoparse/parser-es"
REQUISITOS = (
    "spacy==3.8.11",
    "typer-slim==0.24.0",
    "typer==0.26.3",
    "click==8.1.8",
    "https://github.com/explosion/spacy-models/releases/download/es_core_news_sm-3.8.0/"
    "es_core_news_sm-3.8.0-py3-none-any.whl"
    "#sha256=e451a83d6df79b87e9eed0cb553f03e99e36a3bab18a7b79f0dcfd1fdf875e12",
)
_PRUEBA = [("La vecina rechazó el plan.", "")]


def interprete(entorno: Path = ENTORNO) -> Path:
    return entorno / "bin/python"


def analizar(textos: list[tuple[str, str]], entorno: Path = ENTORNO) -> list[Grafo]:
    """Un grafo por par (unidad, vecindad)."""
    python = interprete(entorno)
    if not python.exists():
        raise FileNotFoundError(
            "Falta el analizador sintáctico. Se instala una sola vez con:\n"
            f"  {sys.executable} -m emoparse.valoracion preparar"
        )
    with tempfile.TemporaryDirectory() as carpeta:
        entrada, salida = Path(carpeta, "textos.json"), Path(carpeta, "grafos.json")
        entrada.write_text(json.dumps(textos, ensure_ascii=False), encoding="utf-8")
        proceso = subprocess.run(
            [str(python), "-I", "-B", sintaxis.__file__, str(entrada), str(salida)],
            capture_output=True,
            text=True,
        )
        if proceso.returncode:
            raise RuntimeError(f"Falló el análisis sintáctico:\n{proceso.stderr[-2000:]}")
        grafos: list[Grafo] = json.loads(salida.read_text(encoding="utf-8"))
        return grafos


def preparar(entorno: Path = ENTORNO) -> None:
    """Crea el entorno si hace falta y comprueba que analice."""
    python = interprete(entorno)
    if not python.exists():
        venv.create(entorno, with_pip=True)
    try:
        analizar(_PRUEBA, entorno)
    except RuntimeError:
        subprocess.run(
            [str(python), "-m", "pip", "install", "--disable-pip-version-check", *REQUISITOS],
            check=True,
        )
        analizar(_PRUEBA, entorno)
