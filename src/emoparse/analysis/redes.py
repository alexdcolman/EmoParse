# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.analysis.redes
#
#  Redes del tablero, calculadas sobre los textos que se están mirando.
#
#  Cuatro maneras de unir puntos: lo que una cuenta hace con otra, el contenido
#  de los textos, la historia emocional y las posiciones compartidas. Todas
#  terminan en lo mismo: vínculos, medidas, comunidades y las publicaciones que
#  hay detrás de cada punto. No usa Streamlit.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

import pandas as pd

from emoparse.network import build_edges, compute_node_metrics, detect_communities, to_graph
from emoparse.network import simulacro_similarity as sim

VINCULO = ["origen", "destino", "peso"]
PUBLICACION = ["comunidad", "codigo", "unidad", "quien", "fecha", "texto", "emociones"]
PERFIL = ["comunidad", "emocion", "foria", "n"]


@dataclass(frozen=True)
class Red:
    """Vínculos y medidas. `detras`: las unidades (texto, frase) de cada punto.

    Una frase nula representa al texto entero.
    """

    vinculos: pd.DataFrame
    medidas: pd.DataFrame
    detras: Mapping[str, Sequence[tuple[str, int | None]]] = field(default_factory=dict)

    @property
    def vacia(self) -> bool:
        return self.vinculos.empty

    @property
    def comunidades(self) -> dict[str, int]:
        """Punto → comunidad, numeradas desde 1 y de mayor a menor."""
        if self.medidas.empty:
            return {}
        return dict(zip(self.medidas["nodo"], self.medidas["comunidad"].astype(int), strict=True))


def medir(vinculos: pd.DataFrame, *, dirigida: bool) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Suma los vínculos repetidos y calcula medidas y comunidades."""
    if vinculos.empty:
        return pd.DataFrame(columns=VINCULO), pd.DataFrame(columns=["nodo", "comunidad"])
    grafo = to_graph(vinculos, directed=dirigida)
    medidas = compute_node_metrics(grafo)
    comunidades = detect_communities(grafo)
    medidas["comunidad"] = [comunidades[n] + 1 for n in medidas["nodo"]]
    sumados = pd.DataFrame(
        [(u, v, d["weight"]) for u, v, d in grafo.edges(data=True)], columns=VINCULO
    )
    return sumados, medidas


# ══════════════════════════════════════════════════════════════════════════════
#  Qué une a los puntos
# ══════════════════════════════════════════════════════════════════════════════


def vinculos_de_interaccion(posts: pd.DataFrame, marcas: pd.DataFrame, tipo: str) -> pd.DataFrame:
    """Vínculos entre cuentas, o entre hashtags que comparten un post."""
    if posts.empty:
        return pd.DataFrame(columns=VINCULO)
    vinculos = build_edges(posts, marcas, graphs=(tipo,))
    return vinculos[VINCULO] if not vinculos.empty else pd.DataFrame(columns=VINCULO)


def detras_de_cuentas(
    posts: pd.DataFrame, nodos: Iterable[str]
) -> dict[str, list[tuple[str, None]]]:
    """Posts de cada cuenta, sin distinguir mayúsculas."""
    propios: dict[str, list[tuple[str, None]]] = {}
    for cuenta, codigo in zip(posts["autor_handle"], posts["post_id"], strict=True):
        propios.setdefault(str(cuenta).lower(), []).append((str(codigo), None))
    return {n: propios.get(n.lower(), []) for n in nodos}


def detras_de_hashtags(
    marcas: pd.DataFrame, nodos: Iterable[str]
) -> dict[str, list[tuple[str, None]]]:
    """Posts que usan cada hashtag."""
    usos: dict[str, dict[tuple[str, None], None]] = {}
    etiquetas = marcas[marcas["tipo"] == "hashtag"]
    for valor, codigo in zip(etiquetas["valor_norm"], etiquetas["codigo"], strict=True):
        usos.setdefault(str(valor).lower(), {})[str(codigo), None] = None
    return {n: list(usos.get(n, ())) for n in nodos}


def vinculos_de_historia(
    emociones: pd.DataFrame, componentes: Sequence[str], parecido: float
) -> pd.DataFrame:
    """Emociones que se parecen en los componentes elegidos."""
    pares = sim.similarity_pairs(sim.build_features(emociones, componentes), umbral=parecido)
    if pares.empty:
        return pd.DataFrame(columns=VINCULO)
    claves = [sim.clave_simulacro(r) for r in emociones.to_dict(orient="records")]
    return pd.DataFrame(
        {
            "origen": [claves[int(i)] for i in pares["i"]],
            "destino": [claves[int(j)] for j in pares["j"]],
            "peso": pares["similitud"].astype(float),
        }
    )


def vinculos_de_posiciones(pares: pd.DataFrame) -> pd.DataFrame:
    """Actores que coinciden más de lo que se enfrentan.

    `pares` viene de `analysis.valoraciones.vinculos`. El peso es la diferencia:
    dos actores con tantos acuerdos como desacuerdos no quedan unidos.
    """
    filas = [
        (p.uno, p.otro, float(len(p.coinciden) - len(p.se_enfrentan)))
        for p in pares.itertuples(index=False)
        if len(p.coinciden) > len(p.se_enfrentan)
    ]
    return pd.DataFrame(filas, columns=VINCULO)


def entre(vinculos: pd.DataFrame, nodos: Collection[str]) -> pd.DataFrame:
    """Vínculos ya calculados que unen puntos presentes."""
    if vinculos.empty:
        return pd.DataFrame(columns=VINCULO)
    presentes = {str(n).lower() for n in nodos}
    estan = [
        str(u).lower() in presentes and str(v).lower() in presentes
        for u, v in zip(vinculos["origen"], vinculos["destino"], strict=True)
    ]
    return vinculos.loc[estan, VINCULO]


# ══════════════════════════════════════════════════════════════════════════════
#  Comunidades
# ══════════════════════════════════════════════════════════════════════════════


def publicaciones(red: Red, textos: pd.DataFrame, emociones: pd.DataFrame) -> pd.DataFrame:
    """Las unidades detrás de cada comunidad, con sus emociones.

    `textos` trae `codigo`, `unidad`, `quien`, `fecha` y `texto`. Una unidad puede
    estar en más de una comunidad, por ejemplo un post con dos hashtags.
    """
    por_lugar: dict[tuple[str, int | None], list[dict[str, Any]]] = {}
    for fila in textos.to_dict(orient="records"):
        for lugar in ((fila["codigo"], int(fila["unidad"])), (fila["codigo"], None)):
            por_lugar.setdefault(lugar, []).append(fila)
    sentidas: dict[tuple[str, int], list[str]] = {}
    for codigo, unidad, tipo in zip(
        emociones.get("codigo", ()), emociones.get("frase_idx", ()), _tipo(emociones), strict=True
    ):
        sentidas.setdefault((str(codigo), int(unidad)), []).append(tipo)

    filas: dict[tuple[int, str, int], dict[str, Any]] = {}
    for nodo, comunidad in red.comunidades.items():
        for lugar in red.detras.get(nodo, ()):
            for texto in por_lugar.get(lugar, ()):
                clave = (texto["codigo"], int(texto["unidad"]))
                filas[comunidad, *clave] = {
                    **{c: texto.get(c) for c in ("codigo", "unidad", "quien", "fecha", "texto")},
                    "comunidad": comunidad,
                    "emociones": ", ".join(dict.fromkeys(sentidas.get(clave, ()))),
                }
    tabla = pd.DataFrame(filas.values(), columns=PUBLICACION)
    return tabla.sort_values(["comunidad", "fecha", "codigo", "unidad"], kind="stable")


def _tipo(emociones: pd.DataFrame) -> list[str]:
    if emociones.empty:
        return []
    canonico = emociones.get("tipo_emocion_canonico", emociones["tipo_emocion"])
    return [
        str(c) if isinstance(c, str) and c else str(crudo)
        for c, crudo in zip(canonico, emociones["tipo_emocion"], strict=True)
    ]


def perfil(detalle: pd.DataFrame, emociones: pd.DataFrame) -> pd.DataFrame:
    """Emociones de cada comunidad: una fila por comunidad, emoción y foria."""
    if detalle.empty or emociones.empty:
        return pd.DataFrame(columns=PERFIL)
    tabla = pd.DataFrame(
        {
            "codigo": emociones["codigo"].astype(str),
            "unidad": emociones["frase_idx"].astype(int),
            "emocion": _tipo(emociones),
            "foria": emociones["foria"].fillna("indeterminado").replace("", "indeterminado"),
        }
    )
    return _contar(detalle[["comunidad", "codigo", "unidad"]].merge(tabla, on=["codigo", "unidad"]))


def perfil_de_historia(emociones: pd.DataFrame, comunidades: Mapping[str, int]) -> pd.DataFrame:
    """Como `perfil`, cuando los puntos son emociones: cada una cuenta en su comunidad."""
    claves = [sim.clave_simulacro(r) for r in emociones.to_dict(orient="records")]
    tabla = pd.DataFrame(
        {
            "comunidad": [comunidades.get(c) for c in claves],
            "emocion": _tipo(emociones),
            "foria": emociones["foria"].fillna("indeterminado").replace("", "indeterminado"),
        }
    ).dropna(subset=["comunidad"])
    return _contar(tabla.astype({"comunidad": int}))


def _contar(cruce: pd.DataFrame) -> pd.DataFrame:
    return (
        cruce.groupby(["comunidad", "emocion", "foria"], as_index=False)
        .size()
        .rename(columns={"size": "n"})
        .sort_values(["comunidad", "n"], ascending=[True, False], kind="stable")
        .reset_index(drop=True)[PERFIL]
    )


def resumen_de_historia(emociones: pd.DataFrame, comunidades: Mapping[str, int]) -> dict[int, str]:
    """Qué cuenta cada comunidad de emociones: la emoción y la fuente más repetidas."""
    tipos: dict[int, Counter[str]] = {}
    fuentes: dict[int, Counter[str]] = {}
    for fila, tipo in zip(emociones.to_dict(orient="records"), _tipo(emociones), strict=True):
        comunidad = comunidades.get(sim.clave_simulacro(fila))
        if comunidad is None:
            continue
        tipos.setdefault(comunidad, Counter())[tipo] += 1
        fuente = str(fila.get("fuente_efectiva") or fila.get("fuente_inferencia") or "").strip()
        fuente = fuente.replace("_", " ")
        if fuente:
            fuentes.setdefault(comunidad, Counter())[fuente] += 1
    salida = {}
    for comunidad, cuenta in tipos.items():
        salida[comunidad] = cuenta.most_common(1)[0][0]
        if comunidad in fuentes:
            salida[comunidad] += f" ante «{fuentes[comunidad].most_common(1)[0][0]}»"
    return salida
