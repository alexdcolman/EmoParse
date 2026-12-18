# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.valoracion.deteccion
#
#  Dos lecturas independientes de la misma ventana y su cruce:
#
#  - directa: lee el texto y copia evidencia, ancla y responsable;
#  - localizada: elige por identificadores sobre el texto analizado
#    sintácticamente, a la vista de las voces ya reconocidas.
#
#  Lo que ve la directa y omite la localizada se rescata; si se contradicen,
#  queda anotado y prevalece la localizada.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from typing import Any

from emoparse.valoracion import anotacion, contratos
from emoparse.valoracion.contratos import MAXIMO, SIN_DESIGNACION, Contrato, ocurrencias_de
from emoparse.valoracion.hipotesis import (
    Grupos,
    auxiliares,
    citar,
    indices,
    intervalos,
    localizadas,
)
from emoparse.valoracion.instrucciones import instruccion
from emoparse.valoracion.modelo import Consulta
from emoparse.valoracion.sintaxis import Grafo
from emoparse.valoracion.voces import Voz

Ocurrencia = dict[str, Any]

TOKENS_DIRECTA = 1200
TOKENS_DIRECTA_UNA = 420
TOKENS_LOCALIZADA = 1200
TOKENS_LOCALIZADA_UNA = 350


@dataclass
class Detecciones:
    ocurrencias: list[Ocurrencia]
    desacuerdos: list[Ocurrencia] = field(default_factory=list)
    fuentes_no_localizadas: list[str] = field(default_factory=list)


def caracteres(tramos: list[tuple[int, int]] | list[list[int]]) -> set[int]:
    return {i for inicio, fin in tramos for i in range(inicio, fin)}


def solapamiento(uno: set[int], otro: set[int]) -> float:
    """Proporción compartida respecto del tramo más corto."""
    return len(uno & otro) / min(len(uno), len(otro)) if uno and otro else 0.0


# ── Lectura directa ──────────────────────────────────────────────────────────


def directa(consultar: Consulta, unidad: str, vecindad: str, marco: str) -> list[Ocurrencia]:
    sistema = instruccion("deteccion_directa")
    usuario = json.dumps(
        {"unidad": unidad, "marco": marco, "vecindad": vecindad}, ensure_ascii=False
    )

    def pedir(fase: str, mensaje: str, maximo: int, tokens: int) -> list[Ocurrencia]:
        contrato = contratos.deteccion_directa(unidad, vecindad, maximo)
        posiciones: list[Ocurrencia] = consultar(fase, sistema, mensaje, contrato, tokens)[
            "posiciones"
        ]
        return posiciones

    def identidad(x: Ocurrencia) -> str | None:
        """Sólo se considera repetición lo que tiene una única ubicación posible."""
        superficie = vecindad if x.get("procedencia") == "contexto" else unidad
        tramos = [ocurrencias_de(unidad, x["evidencia"]), ocurrencias_de(unidad, x["ancla_objeto"])]
        if x["tipo_responsable"] == "otro_actor":
            tramos.append(ocurrencias_de(superficie, x["fuente"]))
        if x["tipo_responsable"] == "indeterminado" or any(len(t) != 1 for t in tramos):
            return None
        return json.dumps([x["tipo_responsable"], x.get("procedencia"), x.get("fuente"), tramos,
                           x["objeto_raw"], x["orientacion"]])  # fmt: skip

    aceptadas: list[Ocurrencia] = []
    vistas: set[str] = set()

    def admitir(x: Ocurrencia) -> bool:
        clave = identidad(x)
        if clave is not None and clave in vistas:
            return False
        aceptadas.append(x)
        if clave is not None:
            vistas.add(clave)
        return True

    iniciales = pedir("D_POS", usuario, MAXIMO, TOKENS_DIRECTA)
    perdidas = sum(not admitir(x) for x in iniciales)
    if len(iniciales) == MAXIMO:
        # Las repetidas ocuparon lugares: se recuperan de a una.
        for i in range(1, 2 * perdidas + 1):
            mensaje = (
                f"{usuario}\nPOSICIONES ACEPTADAS (datos):\n"
                f"{json.dumps(aceptadas, ensure_ascii=False)}\nRecuperá cero o una valoración "
                "todavía no representada. Si no queda ninguna, devolvé lista vacía."
            )
            nuevas = pedir(f"D_REC_{i}", mensaje, 1, TOKENS_DIRECTA_UNA)
            if not nuevas:
                break
            admitir(nuevas[0])
            if len(aceptadas) == MAXIMO:
                break
    return aceptadas


# ── Lectura localizada ───────────────────────────────────────────────────────


def ampliar_designaciones(grafo: Grafo, voces: list[Voz]) -> tuple[Grafo, list[str]]:
    """Agrega como designación las fuentes de las voces que el parser no propuso."""
    nuevo, sin_lugar = copy.deepcopy(grafo), []
    for voz in voces:
        texto = voz["fuente"]
        if voz["tipo_voz"] == "enunciador" or not texto:
            continue
        propuestas = [v for k in ("u", "c") for v in nuevo[k]["candidates"].values()]
        if any(v["text"] == texto for v in propuestas):
            continue
        halladas = [
            (k, tramo, v)
            for k in ("u", "c")
            for tramo, v in intervalos(grafo[k]).items()
            if v["text"] == texto
        ]
        if len(halladas) != 1:
            sin_lugar.append(texto)
            continue
        k, tramo, v = halladas[0]
        nuevo[k]["candidates"][f"{k}:{tramo}"] = v
    return nuevo, sin_lugar


def indicios(voces: list[Voz], grafo: Grafo) -> list[dict[str, Any]]:
    unidad, resultado = grafo["u"]["text"], []
    for voz in voces:
        entera = voz["tipo_voz"] == "enunciador" and voz["fragmento"] == unidad
        if entera or voz["tramo"] is None:
            continue
        fuente = (voz["fuente"] or "").casefold()
        resultado.append(
            {
                "fragmento": voz["fragmento"],
                "ubicacion": voz["tramo"],
                "tipo": voz["tipo_voz"],
                "designaciones": [
                    nombre
                    for k in ("u", "c")
                    for nombre, v in grafo[k]["candidates"].items()
                    if fuente and v["text"].casefold() == fuente
                ],
            }
        )
    return resultado


class Localizada:
    """Detección por identificadores. ``fase`` O es la principal y L la auxiliar."""

    def __init__(
        self, consultar: Consulta, fase: str, grafo: Grafo, voces: list[Voz], marco: str
    ) -> None:
        self.consultar, self.fase, self.grafo = consultar, fase, grafo
        self.principal = fase == "O"
        self.grupos: Grupos = (localizadas if self.principal else auxiliares)(grafo["u"])
        self.tramos = intervalos(grafo["u"])
        nombre = "deteccion_localizada" if self.principal else "deteccion_auxiliar"
        self.sistema, self.usuario = anotacion.solicitud(
            grafo, self.grupos, indicios(voces, grafo), marco, instruccion(nombre)
        )

    def _contrato(self, maximo: int) -> Contrato:
        designaciones = (*self.grafo["u"]["candidates"], *self.grafo["c"]["candidates"])
        return contratos.deteccion_localizada(
            self.grupos, self.tramos, designaciones, maximo=maximo, discriminada=self.principal
        )

    def _proyectar(self, x: dict[str, Any]) -> Ocurrencia:
        elegido = x["responsable"]
        if self.principal:
            elegido = elegido.get("designacion", elegido["tipo"])
        evidencia = self.grupos[x["predicacion"]]
        resultado: Ocurrencia = {"tipo_responsable": elegido}
        if elegido not in SIN_DESIGNACION:
            lugar = self.grafo[elegido[0]]["candidates"][elegido]
            resultado = {
                "tipo_responsable": "otro_actor",
                "fuente": lugar["text"],
                "procedencia": "unidad" if elegido[0] == "u" else "contexto",
                "localizacion_fuente": lugar,
            }
        return {
            **resultado,
            "orientacion": x["orientacion"],
            "ancla_objeto": self.tramos[x["ancla"]]["text"],
            "evidencias": [self.tramos[tramo] for tramo in evidencia],
            "deteccion": "localizada",
            "hipotesis": x["predicacion"],
            "ids": {"ancla": x["ancla"], "responsable": elegido, "evidencia": evidencia},
        }

    def detectar(self) -> list[Ocurrencia]:
        if not self.grupos:
            return []
        aceptadas: list[Ocurrencia] = []
        vistas: set[str] = set()

        def clave(x: Ocurrencia) -> str:
            return json.dumps([x["ids"], x["orientacion"]], sort_keys=True)

        def admitir(x: dict[str, Any]) -> bool:
            nueva = self._proyectar(x)
            anonima = nueva["tipo_responsable"] in {"indeterminado", "no_resuelto"}
            if not anonima and clave(nueva) in vistas:
                return False
            vistas.add(clave(nueva))
            aceptadas.append(nueva)
            return True

        def una_mas(i: int) -> dict[str, Any] | None:
            mensaje = anotacion.recuperacion(self.usuario, aceptadas)
            fase, contrato = f"{self.fase}_REC_{i}", self._contrato(1)
            respuesta = self.consultar(
                fase, self.sistema, mensaje, contrato, TOKENS_LOCALIZADA_UNA
            )["ocurrencias"]
            return respuesta[0] if respuesta else None

        iniciales = self.consultar(
            f"{self.fase}_POS", self.sistema, self.usuario, self._contrato(MAXIMO),
            TOKENS_LOCALIZADA,
        )["ocurrencias"]  # fmt: skip
        perdidas = sum(not admitir(x) for x in iniciales)
        if len(iniciales) < MAXIMO:
            return aceptadas
        # Llenó sus cuatro lugares. Primero se reponen los que ocuparon repetidas...
        for i in range(1, 2 * perdidas + 1):
            x = una_mas(i)
            if x is None:
                break
            admitir(x)
            if len(aceptadas) == MAXIMO:
                break
        # ...y después la principal sigue mientras encuentre valoraciones nuevas.
        for i in range(1, MAXIMO + 1 if self.principal else 1):
            x = una_mas(i)
            if x is None or clave(self._proyectar(x)) in vistas:
                break
            nueva = self._proyectar(x)
            vistas.add(clave(nueva))
            aceptadas.append(nueva)
        return aceptadas


# ── Cruce ────────────────────────────────────────────────────────────────────


def _sin_responsable(x: Ocurrencia, grafo: Grafo, voces: list[Voz]) -> bool:
    """La designación elegida no puede ser quien habla.

    Sólo dos construcciones, siempre con una marca de discurso referido: tercera
    del plural sin sujeto («dicen en la radio que…») y relativa libre sin
    antecedente («hay quien dice que…»).
    """
    elegido = x["ids"]["responsable"]
    if not elegido.startswith("u:") or grafo["c"]["text"].strip():
        return False
    tokens, propios = grafo["u"]["tokens"], indices(elegido)
    cabezas = [t for t in tokens if t["i"] in propios and t["head"] not in propios]
    if len(cabezas) != 1:
        return False
    fuente = cabezas[0]
    verbo = tokens[fuente["head"] - 1]
    if not all(r in verbo["morph"] for r in ("Person=3", "Number=Plur", "VerbForm=Fin")):
        return False
    referida = any(
        v["tipo_voz"] != "enunciador"
        and any(v["fragmento"] in e["text"] or e["text"] in v["fragmento"] for e in x["evidencias"])
        and any(a <= verbo["start"] and verbo["end"] <= z for a, z in v["tramos_marca"])
        for v in voces
    )
    if not referida:
        return False
    sujetos = [
        t for t in tokens
        if t["head"] == verbo["i"] and t["dep"].startswith(("nsubj", "csubj"))
    ]  # fmt: skip
    if fuente["dep"] in {"obj", "iobj", "obl"} and not sujetos:
        return True
    auxiliar = tokens[verbo["head"] - 1]
    return (
        len(propios) == 1
        and (fuente["pos"], fuente["dep"]) == ("PRON", "nsubj")
        and "PronType=Int,Rel" in fuente["morph"]
        and sujetos == [fuente]
        and (verbo["dep"], auxiliar["pos"], auxiliar["dep"]) == ("ccomp", "AUX", "ROOT")
        and fuente["i"] == auxiliar["i"] + 1
        and "Person=3" in auxiliar["morph"]
        and "Number=Sing" in auxiliar["morph"]
    )


def _ajustar(
    ocurrencias: list[Ocurrencia], grafo: Grafo, grupos: Grupos, voces: list[Voz]
) -> list[Ocurrencia]:
    resultado = []
    for x in ocurrencias:
        x = {**x, "ids": dict(x["ids"])}
        ancla = indices(x["ids"]["ancla"])
        actual = {i for tramo in x["ids"]["evidencia"] for i in indices(tramo)}
        if ancla.isdisjoint(actual):
            # El ancla quedó fuera de la evidencia: se suma si hay una hipótesis exacta.
            opciones = [
                (nombre, ids)
                for nombre, ids in grupos.items()
                if len(ids) > 1 and {i for t in ids for i in indices(t)} == actual | ancla
            ]
            if len(opciones) == 1:
                x["hipotesis"], x["ids"]["evidencia"] = opciones[0]
                x["evidencias"] = [citar(grafo["u"], tramo) for tramo in opciones[0][1]]
        if _sin_responsable(x, grafo, voces):
            for campo in ("fuente", "procedencia", "localizacion_fuente"):
                x.pop(campo, None)
            x["tipo_responsable"] = x["ids"]["responsable"] = "indeterminado"
        resultado.append(x)
    return resultado


def _con_sujeto_expreso(x: Ocurrencia, grafo: Grafo, directas: list[Ocurrencia]) -> bool:
    """Admite una ocurrencia auxiliar sólo si el responsable es sujeto del predicado citado."""
    elegido = x["ids"]["responsable"]
    if not elegido.startswith("u:"):
        return False
    tokens, propios = grafo["u"]["tokens"], indices(elegido)
    evidencia = {i for tramo in x["ids"]["evidencia"] for i in indices(tramo)}
    sujeto = any(
        t["i"] in propios
        and t["dep"] == "nsubj"
        and t["head"] in evidencia
        and "VerbForm=Fin" in tokens[t["head"] - 1]["morph"]
        for t in tokens
    )

    def coincide(uno: str, otro: str) -> bool:
        return uno.casefold() in otro.casefold() or otro.casefold() in uno.casefold()

    return (
        propios <= evidencia
        and sujeto
        and any(coincide(e["text"], d["evidencia"]) for d in directas for e in x["evidencias"])
    )


def _palabras_completas(texto: str, inicio: int, fin: int) -> bool:
    partida = any(
        0 < i < len(texto) and texto[i - 1].isalnum() and texto[i].isalnum() for i in (inicio, fin)
    )
    return not partida and any(letra.isalpha() for letra in texto[inicio:fin])


def cruzar(
    directas: list[Ocurrencia], finales: list[Ocurrencia], unidad: str, vecindad: str
) -> tuple[list[Ocurrencia], list[Ocurrencia]]:
    """(rescatadas, desacuerdos) de la lectura directa respecto de la localizada."""
    rescatadas, desacuerdos = [], []
    for x in directas:
        inicio, fin = ocurrencias_de(unidad, x["evidencia"])[0]
        evidencia = caracteres([(inicio, fin)])
        cercanas = [
            y
            for y in finales
            if solapamiento(
                evidencia, caracteres([(e["start"], e["end"]) for e in y["evidencias"]])
            )
            >= 0.5
        ]
        decision = (x["tipo_responsable"], x["orientacion"])
        if any((y["tipo_responsable"], y["orientacion"]) == decision for y in cercanas):
            continue
        if cercanas:
            desacuerdos.append(x)
        elif _palabras_completas(unidad, inicio, fin):
            nueva = {k: x[k] for k in ("tipo_responsable", "orientacion", "ancla_objeto")}
            nueva["evidencias"] = [{"start": inicio, "end": fin, "text": unidad[inicio:fin]}]
            nueva["deteccion"] = "directa"
            if "fuente" in x:
                nueva |= {"fuente": x["fuente"], "procedencia": x["procedencia"]}
                if x["procedencia"] == "unidad":
                    a, z = ocurrencias_de(unidad, x["fuente"])[0]
                    nueva["localizacion_fuente"] = {"start": a, "end": z, "text": unidad[a:z]}
            rescatadas.append(nueva)
    return rescatadas, desacuerdos


def detectar(
    consultar: Consulta, grafo: Grafo, voces: list[Voz], directas: list[Ocurrencia], marco: str
) -> Detecciones:
    """Lectura localizada y cruce con la directa."""
    ampliado, sin_lugar = ampliar_designaciones(grafo, voces)
    principal = Localizada(consultar, "O", ampliado, voces, marco)
    ocurrencias = _ajustar(principal.detectar(), ampliado, principal.grupos, voces)
    if not ocurrencias and directas:
        auxiliar = Localizada(consultar, "L", grafo, voces, marco)
        ocurrencias = [x for x in auxiliar.detectar() if _con_sujeto_expreso(x, ampliado, directas)]
    rescatadas, desacuerdos = cruzar(directas, ocurrencias, grafo["u"]["text"], grafo["c"]["text"])
    return Detecciones([*ocurrencias, *rescatadas], desacuerdos, sin_lugar)
