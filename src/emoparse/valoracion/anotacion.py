# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.valoracion.anotacion
#
#  Texto anotado que lee el modelo en la detección localizada: cada palabra
#  lleva su número en superíndice y cada designación va entre corchetes. Las
#  tablas de números cuestan muchos más tokens, porque Gemma codifica cada
#  cifra por separado.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
import re
from collections import defaultdict
from collections.abc import Iterable
from typing import Any

from emoparse.valoracion.hipotesis import Grupos, limites
from emoparse.valoracion.sintaxis import Grafo

LEYENDA_ARGUMENTOS = (
    " Argumentos: predicado y sus argumentos (s sujeto, o objeto, i objeto indirecto, a agente,"
    " c cláusula)."
)
MAX_DESIGNACIONES = 3

_CIFRAS = "⁰¹²³⁴⁵⁶⁷⁸⁹"
_A_SUPERINDICE = str.maketrans("0123456789", _CIFRAS)
_DESDE_SUPERINDICE = str.maketrans(_CIFRAS, "0123456789")
_RESERVADO = re.compile("[" + re.escape("[]\\" + _CIFRAS) + "]")
_PIEZA = re.compile(
    r"\\(.)|(\[)|(\])|([" + _CIFRAS + r"]+)|([^\[\]\\" + _CIFRAS + r"]+)", re.DOTALL
)
_ARGUMENTOS = {"nsubj": "s", "csubj": "s", "obj": "o", "iobj": "i", "ccomp": "c"}


def anotar(superficie: Grafo, numeradas: Iterable[int] = ()) -> tuple[str, list[tuple[int, int]]]:
    """Texto anotado y designaciones que se cruzan con otra y van aparte."""
    anidadas: list[tuple[int, int]] = []
    cruzadas: list[tuple[int, int]] = []
    tramos = [limites(nombre) for nombre in superficie["candidates"]]
    for bajo, alto in sorted(tramos, key=lambda t: (t[1] - t[0], t)):
        cruza = any(bajo < a <= alto < b or a < bajo <= b < alto for a, b in anidadas)
        (cruzadas if cruza else anidadas).append((bajo, alto))
    abren: dict[int, int] = defaultdict(int)
    cierran: dict[int, int] = defaultdict(int)
    for bajo, alto in anidadas:
        abren[bajo] += 1
        cierran[alto] += 1
    numeros = {i for tramo in tramos for i in tramo} | set(numeradas)
    texto, cursor, salida = superficie["text"], 0, []
    for token in superficie["tokens"]:
        i = token["i"]
        salida.append(_RESERVADO.sub(r"\\\g<0>", texto[cursor : token["start"]]))
        salida.append("[" * abren[i] + _RESERVADO.sub(r"\\\g<0>", token["text"]))
        salida.append((str(i).translate(_A_SUPERINDICE) if i in numeros else "") + "]" * cierran[i])
        cursor = token["end"]
    salida.append(_RESERVADO.sub(r"\\\g<0>", texto[cursor:]))
    return "".join(salida), sorted(cruzadas)


def leer(anotado: str) -> tuple[str, dict[int, int], list[tuple[int, int]]]:
    """Inversa de ``anotar``: texto, final de cada palabra numerada y corchetes."""
    texto, finales, tramos, pila, esperado = "", {}, [], [], 0
    for pieza in _PIEZA.finditer(anotado):
        if pieza.start() != esperado:
            raise ValueError("Anotación ilegible")
        esperado = pieza.end()
        escapado, abre, cierra, numero, comun = pieza.groups()
        if abre:
            pila.append(len(texto))
        elif cierra:
            tramos.append((pila.pop(), len(texto)))
        elif numero:
            finales[int(numero.translate(_DESDE_SUPERINDICE))] = len(texto)
        else:
            texto += escapado or comun
    if pila or esperado != len(anotado):
        raise ValueError("Anotación ilegible")
    return texto, finales, tramos


def argumentos(superficie: Grafo) -> str:
    grupos: dict[int, list[str]] = defaultdict(list)
    for token in superficie["tokens"]:
        dependencia = token["dep"]
        marca = "a" if dependencia == "obl:agent" else _ARGUMENTOS.get(dependencia.split(":")[0])
        if marca and token["head"] != token["i"]:
            grupos[token["head"]].append(marca + str(token["i"]))
    return "; ".join(" ".join([str(cabeza), *items]) for cabeza, items in sorted(grupos.items()))


def _voz(voz: dict[str, Any], grafo: Grafo) -> str:
    inicio, fin = voz["ubicacion"]
    tokens = grafo["u"]["tokens"]
    primero = [t["i"] for t in tokens if t["start"] == inicio]
    ultimo = [t["i"] for t in tokens if t["end"] == fin]
    fragmento = json.dumps(voz["fragmento"], ensure_ascii=False)
    nombres = voz["designaciones"]
    if len(nombres) > MAX_DESIGNACIONES:
        # Todas tienen el mismo texto: nombrarlo equivale a listarlas.
        texto = grafo[nombres[0][0]]["candidates"][nombres[0]]["text"]
        nombres = [json.dumps(texto, ensure_ascii=False)]
    donde = f"{primero[0]}-{ultimo[0]}" if primero and ultimo else fragmento
    return " ".join([donde, str(voz["tipo"]), *nombres])


def solicitud(
    grafo: Grafo, grupos: Grupos, voces: list[dict[str, Any]], marco: str, instruccion: str
) -> tuple[str, str]:
    """Instrucción y mensaje de la detección localizada."""
    unidad, contexto = grafo["u"], grafo["c"]
    bordes = {i for ids in grupos.values() for tramo in ids for i in limites(tramo)}
    visibles = {t["i"] for t in unidad["tokens"] if t["pos"] not in {"PUNCT", "SPACE"}}
    texto, cruzadas = anotar(unidad, visibles | bordes)
    vecindad, ajenas = anotar(contexto)
    relaciones = argumentos(unidad)
    hipotesis = "; ".join(f"{nombre} {'+'.join(ids)}" for nombre, ids in grupos.items())
    secciones = [("UNIDAD", texto), ("HIPÓTESIS P", hipotesis)]
    if relaciones:
        secciones.append(("ARGUMENTOS", relaciones))
    secciones += [
        (
            "VOCES AUXILIARES (tramo, tipo, designaciones coincidentes)",
            "; ".join(_voz(voz, grafo) for voz in voces) or "ninguna",
        ),
        ("VECINDAD", vecindad or "(sin vecindad)"),
    ]
    otras = [f"u:{a}-{z}" for a, z in cruzadas] + [f"c:{a}-{z}" for a, z in ajenas]
    if otras:
        secciones.append(("OTRAS DESIGNACIONES", " ".join(otras)))
    secciones.append(("MARCO", marco.strip()))
    sistema = instruccion.replace("{argumentos}", LEYENDA_ARGUMENTOS if relaciones else "")
    return sistema, "\n".join(f"{titulo}:\n{cuerpo}" for titulo, cuerpo in secciones)


def recuperacion(mensaje: str, aceptadas: list[dict[str, Any]]) -> str:
    """Pide una valoración más, a la vista de las ya aceptadas."""
    lineas = "; ".join(
        " ".join([x["hipotesis"], x["ids"]["ancla"], x["ids"]["responsable"], x["orientacion"]])
        for x in aceptadas
    )
    return (
        f"{mensaje}\nOCURRENCIAS ACEPTADAS (hipótesis, ancla, responsable, orientación):\n{lineas}"
        "\nTAREA:\nRecuperá cero o una valoración diferente; lista vacía si no queda ninguna."
    )
