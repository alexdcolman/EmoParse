# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.valoracion.analisis
#
#  Recorrido completo de una unidad: voces, detección doble, objeto,
#  orientación y agrupamiento.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from emoparse.valoracion import contratos, deteccion
from emoparse.valoracion.contratos import ocurrencias_de
from emoparse.valoracion.deteccion import Ocurrencia, caracteres, solapamiento
from emoparse.valoracion.instrucciones import instruccion
from emoparse.valoracion.modelo import Consulta
from emoparse.valoracion.sintaxis import Grafo
from emoparse.valoracion.unidades import Unidad, Ventana, ventanas
from emoparse.valoracion.voces import Polifonia

Posicion = dict[str, Any]

TOKENS_NOTA = 300
#: Cuatro objetos con su justificación completa no deben truncarse.
TOKENS_OBJETO = 1500
TOKENS_ORIENTACION = 500

_ANONIMAS = {"indeterminado", "no_resuelto"}
_VACIAS = frozenset(
    "el la los las lo un una unos unas de del que en a al y o su sus se por para con".split()
)


@dataclass
class Resultado:
    unidad: Unidad
    posiciones: list[Posicion]
    nota: str | None = None
    desacuerdos: list[dict[str, Any]] = field(default_factory=list)
    fuentes_no_localizadas: list[str] = field(default_factory=list)


def _nota(consultar: Consulta, unidad: Unidad) -> str | None:
    """Nota breve que desambigua referentes. Nunca es evidencia."""
    datos = {
        "unidad": unidad.texto,
        "metadatos_dato": unidad.marco,
        "resumen_previo_inferencia_provisional": unidad.resumen,
        "unidad_anterior_texto_vecino": unidad.anterior,
        "unidad_posterior_texto_vecino": unidad.posterior,
    }
    notas = consultar(
        "NOTA_C", instruccion("nota"), json.dumps(datos, ensure_ascii=False),
        contratos.nota(), TOKENS_NOTA,
    )["notas"]  # fmt: skip
    return notas[0] if notas else None


def _caracterizar(
    consultar: Consulta, ventana: Ventana, ocurrencias: list[Ocurrencia], nota: str | None
) -> list[Posicion]:
    """Qué objeto recibe cada valoración y con qué orientación."""
    aviso = "\n" + instruccion("aviso_nota") if nota else ""
    contrato = contratos.objetos(ventana.texto, ventana.vecindad) if ocurrencias else None
    resultado = []
    for x in ocurrencias:
        assert contrato is not None
        fijados = {k: x[k] for k in ("tipo_responsable", "fuente", "evidencias") if k in x}
        datos: dict[str, Any] = {
            "unidad": ventana.texto,
            "contexto": ventana.vecindad,
            "marco": ventana.marco,
            "ocurrencia": fijados,
        }
        previa = {"hipotesis_ancla_previa": x["ancla_objeto"]}
        agregado = {"nota_provisional_no_evidencia": nota} if nota else {}
        propuestos = consultar(
            "OBJETO_CTX", instruccion("objeto") + aviso,
            json.dumps({**datos, **previa, **agregado}, ensure_ascii=False),
            contrato, TOKENS_OBJETO,
        )["objetos"]  # fmt: skip
        vistos = set()
        for objeto in propuestos:
            formulado, ancla = objeto["objeto_raw"], objeto["ancla_objeto"]
            clave = (formulado.casefold().strip(), ancla, objeto["orientacion"])
            if clave in vistos:
                continue
            vistos.add(clave)
            elegido = {"objeto": {"objeto_raw": formulado, "ancla_objeto": ancla}}
            evaluacion = consultar(
                "ORIENTACION_E", instruccion("orientacion") + aviso,
                json.dumps({**datos, **elegido, **agregado}, ensure_ascii=False),
                contratos.orientacion(), TOKENS_ORIENTACION,
            )  # fmt: skip
            if evaluacion["estado"] == "sin_evaluacion":
                continue
            resultado.append(_posicion(x, objeto, evaluacion, ventana))
    return resultado


def _posicion(
    x: Ocurrencia, objeto: dict[str, Any], evaluacion: dict[str, Any], ventana: Ventana
) -> Posicion:
    """Relación con posiciones referidas a la unidad completa."""

    def tramo(inicio: int, fin: int) -> list[int]:
        return [inicio + ventana.desde, fin + ventana.desde]

    ancla, lugar = objeto["ancla_objeto"], x.get("localizacion_fuente")
    en_unidad = x.get("procedencia") == "unidad" and lugar
    return {
        "responsable": x["tipo_responsable"],
        "fuente": x.get("fuente"),
        "procedencia_fuente": x.get("procedencia"),
        "tramo_fuente": tramo(lugar["start"], lugar["end"]) if en_unidad and lugar else None,
        "objeto": objeto["objeto_raw"],
        "ancla": ancla,
        "procedencia_ancla": "unidad" if ancla in ventana.texto else "contexto",
        "tramos_ancla": [tramo(a, z) for a, z in ocurrencias_de(ventana.texto, ancla)],
        "orientacion": evaluacion["estado"].removeprefix("evaluacion_"),
        "justificacion": evaluacion["justificacion"],
        "evidencias": [
            {"tramo": tramo(e["start"], e["end"]), "texto": e["text"]} for e in x["evidencias"]
        ],
        "deteccion": x["deteccion"],
    }


# ── Agrupamiento ─────────────────────────────────────────────────────────────


def _evidencia(x: Posicion) -> set[int]:
    return caracteres([e["tramo"] for e in x["evidencias"]])


def _palabras(texto: str) -> set[str]:
    return {w for w in re.findall(r"\w+", texto.casefold()) if w not in _VACIAS}


def _mismo_objeto(x: Posicion, y: Posicion) -> bool:
    """Misma ancla en el texto o formulaciones mayormente iguales."""
    if any(
        solapamiento(caracteres([a]), caracteres([b])) >= 0.5
        for a in x["tramos_ancla"]
        for b in y["tramos_ancla"]
    ):
        return True
    una, otra = _palabras(x["objeto"]), _palabras(y["objeto"])
    return bool(una | otra) and len(una & otra) / len(una | otra) >= 0.5


def _mismo_acto(x: Posicion, y: Posicion) -> bool:
    return (
        x["responsable"] == y["responsable"]
        and (x["fuente"] or "").casefold() == (y["fuente"] or "").casefold()
        and x["orientacion"] == y["orientacion"]
        and solapamiento(_evidencia(x), _evidencia(y)) >= 0.8
        and _mismo_objeto(x, y)
    )


def _identicas(x: Posicion, y: Posicion) -> bool:
    """La misma relación vista desde dos ventanas que comparten oración."""
    iguales = ("responsable", "tramo_fuente", "tramos_ancla", "objeto", "orientacion")
    ubicada = x["responsable"] == "enunciador" or x["tramo_fuente"] is not None
    return (
        ubicada
        and len(x["tramos_ancla"]) == 1
        and all(x[k] == y[k] for k in iguales)
        and [e["tramo"] for e in x["evidencias"]] == [e["tramo"] for e in y["evidencias"]]
    )


def agrupar(posiciones: list[Posicion]) -> list[Posicion]:
    """Reúne las repeticiones del mismo acto. No borra: quedan como variantes."""
    unicas: list[Posicion] = []
    for x in posiciones:
        if not any(_identicas(x, y) for y in unicas):
            unicas.append(x)
    resultado: list[Posicion] = []
    for x in unicas:
        par = next((y for y in resultado if _mismo_acto(x, y)), None)
        if par is None or x["responsable"] in _ANONIMAS:
            resultado.append({**x, "variantes": []})
        else:
            par["variantes"].append(x)
    return resultado


# ── Recorrido ────────────────────────────────────────────────────────────────


def analizar(unidad: Unidad, grafos: list[Grafo], consultar: Consulta) -> Resultado:
    """Posiciones valorativas de una unidad. ``grafos``: uno por ventana."""
    vistas = ventanas(unidad)
    if len(vistas) != len(grafos):
        raise ValueError("Falta el análisis sintáctico de alguna ventana")
    resultado = Resultado(unidad, [], _nota(consultar, unidad))
    halladas: list[Posicion] = []
    for ventana, grafo in zip(vistas, grafos, strict=True):
        if (grafo["u"]["text"], grafo["c"]["text"]) != (ventana.texto, ventana.vecindad):
            raise ValueError("El análisis sintáctico corresponde a otro texto")
        partes = (ventana.texto, ventana.vecindad, ventana.marco)
        voces = Polifonia(consultar, *partes).catalogo()
        directas = deteccion.directa(consultar, *partes)
        detectadas = deteccion.detectar(consultar, grafo, voces, directas, ventana.marco)
        halladas += _caracterizar(consultar, ventana, detectadas.ocurrencias, resultado.nota)
        resultado.desacuerdos += [
            {k: v for k, v in x.items() if k != "justificacion"} for x in detectadas.desacuerdos
        ]
        resultado.fuentes_no_localizadas += detectadas.fuentes_no_localizadas
    resultado.posiciones = agrupar(halladas)
    return resultado
