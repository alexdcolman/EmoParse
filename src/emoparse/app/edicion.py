# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.edicion
#
#  Con qué textos se parte, si un cambio se puede usar y cuánto agranda la
#  consulta. Lo usa la página Edición. Sin Streamlit.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
from jinja2 import TemplateError

from emoparse.app._knowledge import _knowledge_dir
from emoparse.core import versiones
from emoparse.core.prompts import _loader
from emoparse.core.versiones import Clave, Version
from emoparse.knowledge.loader import KnowledgeError, KnowledgeLoader

#: Letras por token en los prompts del proyecto, para un cálculo aproximado.
LETRAS_POR_TOKEN = 3.6

TIPOS = {
    "plantilla": "Prompt",
    "heuristica": "Heurística",
    "conocimiento": "Ontología",
}


@dataclass(frozen=True)
class Aviso:
    texto: str
    #: Impide guardar.
    grave: bool = False


def del_proyecto(clave: Clave) -> str | None:
    """El texto que usa hoy el proyecto, sin ninguna versión."""
    tipo, nombre = clave
    try:
        with versiones.usar(None):
            if tipo == "plantilla":
                return _loader.fuente(nombre)
            return (_knowledge_dir() / nombre).read_text(encoding="utf-8")
    except OSError:
        return None


def usados(recursos: pd.DataFrame) -> dict[Clave, str]:
    """Lo último que usó la corrida, de todas sus etapas."""
    if recursos.empty:
        return {}
    utiles = recursos[recursos["tipo"].isin(list(TIPOS))].sort_values("desde", kind="stable")
    return {
        (t, n): x for t, n, x in zip(utiles["tipo"], utiles["nombre"], utiles["texto"], strict=True)
    }


def distintos(textos: Mapping[Clave, str]) -> dict[Clave, str]:
    """Los que ya no son iguales en el proyecto: cambiaron después de esa corrida."""
    return {c: t for c, t in textos.items() if (hoy := del_proyecto(c)) is not None and hoy != t}


def para_guardar(
    cambios: Mapping[Clave, str], de_la_corrida: Mapping[Clave, str], desde: Version | None
) -> dict[Clave, str]:
    """Lo que tiene que llevar la versión para que sólo cambie lo que se editó.

    Si se parte de la corrida, suma los textos que el proyecto cambió después.
    """
    if desde is not None:
        return dict(cambios)
    return {**distintos(de_la_corrida), **cambios}


# ══════════════════════════════════════════════════════════════════════════════
#  Comprobaciones
# ══════════════════════════════════════════════════════════════════════════════


def revisar(clave: Clave, texto: str, original: str) -> list[Aviso]:
    """Lo que haría fallar la corrida, y lo que conviene mirar antes de usarlo."""
    if not texto.strip():
        return [Aviso("El texto está vacío.", grave=True)]
    if clave[0] == "plantilla":
        return _revisar_prompt(texto, original)
    if clave[0] == "conocimiento":
        return _revisar_json(clave[1], texto, original)
    return []


def _revisar_prompt(texto: str, original: str) -> list[Aviso]:
    try:
        ahora = _loader.variables(texto)
    except TemplateError as error:
        lugar = f" en el renglón {error.lineno}" if getattr(error, "lineno", None) else ""
        return [Aviso(f"Las llaves no cierran bien{lugar}: {error.message}", grave=True)]
    antes = _loader.variables(original)
    if nuevas := ahora - antes:
        puede = f"Puede completar {_llaves(antes)}." if antes else "No completa ningún dato."
        return [Aviso(f"El programa no sabe completar {_llaves(nuevas)}. {puede}", grave=True)]
    if faltan := antes - ahora:
        return [Aviso(f"El modelo ya no va a recibir {_llaves(faltan)}.")]
    return []


def _llaves(nombres: set[str]) -> str:
    return ", ".join(f"{{{{ {n} }}}}" for n in sorted(nombres))


def _revisar_json(nombre: str, texto: str, original: str) -> list[Aviso]:
    try:
        ahora = json.loads(texto)
    except json.JSONDecodeError as error:
        return [
            Aviso(f"No se entiende el renglón {error.lineno}: {_traducir(error.msg)}.", grave=True)
        ]
    try:
        antes = json.loads(original)
    except json.JSONDecodeError:
        antes = None
    if type(ahora) is not type(antes) and antes is not None:
        return [Aviso("Cambió la forma del archivo: empezaba con otro tipo de dato.", grave=True)]
    if isinstance(antes, dict) and (faltan := set(antes) - set(ahora)):
        return [Aviso(f"Faltan secciones del archivo: {', '.join(sorted(faltan))}.", grave=True)]
    if error_de_forma := _no_se_puede_leer(nombre, ahora, antes):
        return [Aviso(error_de_forma, grave=True)]
    entradas_antes, entradas_ahora = _entradas(antes), _entradas(ahora)
    avisos = []
    for que, cuales in (
        ("Se agrega", entradas_ahora - entradas_antes),
        ("Se quita", entradas_antes - entradas_ahora),
    ):
        if cuales:
            visibles = ", ".join(sorted(cuales)[:8]) + ("…" if len(cuales) > 8 else "")
            avisos.append(Aviso(f"{que}: {visibles}."))
    return avisos


def _no_se_puede_leer(nombre: str, ahora: object, antes: object) -> str:
    """El cargador exige cierta forma; sólo se controla si el original la cumplía."""
    if not isinstance(ahora, dict) or not isinstance(antes, dict):
        return ""
    try:
        KnowledgeLoader._extract_definitions(antes, Path(nombre))
    except KnowledgeError:
        return ""
    try:
        KnowledgeLoader._extract_definitions(ahora, Path(nombre))
    except KnowledgeError:
        return "Alguna entrada perdió su forma: cada una tiene que llevar sus campos entre llaves."
    return ""


def _entradas(dato: object) -> set[str]:
    """Los nombres de las entradas: el primer nivel que no es una única envoltura."""
    if not isinstance(dato, dict):
        return set()
    if len(dato) == 1 and isinstance(interno := next(iter(dato.values())), dict):
        return set(interno)
    grandes = [set(v) for v in dato.values() if isinstance(v, dict)]
    return set(dato).union(*grandes)


_MENSAJES = {
    "Expecting ',' delimiter": "falta una coma antes de este punto",
    "Expecting property name enclosed in double quotes": "falta un nombre entre comillas, "
    "o sobra una coma",
    "Expecting value": "falta un valor, o sobra una coma",
    "Expecting ':' delimiter": "faltan los dos puntos",
    "Extra data": "sobra texto después del final",
    "Illegal trailing comma before end of object": "sobra una coma antes de la llave",
    "Illegal trailing comma before end of array": "sobra una coma antes del corchete",
}


def _traducir(mensaje: str) -> str:
    return _MENSAJES.get(mensaje, mensaje)


# ══════════════════════════════════════════════════════════════════════════════
#  Tamaño
# ══════════════════════════════════════════════════════════════════════════════


def tokens(texto: str) -> int:
    return round(len(texto) / LETRAS_POR_TOKEN)


def consulta_de_muestra(recursos: pd.DataFrame, etapa: str) -> str:
    """La primera consulta que se le hizo al modelo en esa etapa."""
    if recursos.empty:
        return ""
    propias = recursos[(recursos["stage"] == etapa) & (recursos["tipo"] == "consulta")]
    return "\n".join(propias["texto"])


def nombre_libre(etapa: str) -> str:
    """Un nombre de versión sin usar, para no tener que pensarlo."""
    base = re.sub(r"[^a-z0-9]+", "-", etapa.lower()).strip("-")
    ocupados = {v.nombre for v in versiones.listar()}
    return next(f"{base}-{i}" for i in range(1, 1000) if f"{base}-{i}" not in ocupados)
