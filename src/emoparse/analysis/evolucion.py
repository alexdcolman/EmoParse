# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.analysis.evolucion
#
#  Secuencia de emociones a lo largo de uno o varios textos.
#
#  Ordena las unidades de cada serie, ubica cada emoción en su unidad con una
#  altura ordinal y calcula hacia dónde se inclina cada tramo. La ambiforia y la
#  aforia no se juntan: la primera suma en los dos polos; la segunda, en ninguno.
#  El gráfico y la tabla exportada salen de las mismas dos tablas.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import pandas as pd

#: La escala es ordinal: 2 no significa el doble de 1. Una intensidad que no es
#: clara se cuenta como baja y se señala aparte con `intensidad_clara`.
ALTURAS = {"alta": 2, "baja": 1}
VENTANA = 7

#: Columnas de la emoción que acompañan a cada unidad en la tabla exportada.
COLUMNAS_EMOCION = (
    "tipo_emocion",
    "tipo_emocion_canonico",
    "dominio",
    "experienciador_efectivo",
    "rol_experienciador",
    "experienciador_marca",
    "fuente_efectiva",
    "fuente_marca",
    "foria",
    "intensidad",
    "dominancia",
    "tipo_atribucion",
    "modo_semiotizacion",
    "estatuto_realizacion",
    "temporalidad",
)


@dataclass(frozen=True)
class Secuencia:
    """Unidades en orden, con o sin emociones, y las emociones ubicadas en ellas."""

    unidades: pd.DataFrame
    emociones: pd.DataFrame


def ordenar(codigos: Sequence[str], momentos: Mapping[str, str]) -> list[str]:
    """Textos por fecha; los que no tienen, al final y en el orden recibido."""
    return sorted(codigos, key=lambda c: (not momentos.get(c), momentos.get(c, "")))


def armar(
    series: Mapping[str, Sequence[str]],
    unidades: Mapping[str, Sequence[tuple[int, str]]],
    emociones: pd.DataFrame,
    momentos: Mapping[str, str],
    ventana: int = VENTANA,
) -> Secuencia:
    """Ubica las emociones de cada serie en la secuencia completa de sus unidades.

    `series` da los textos de cada serie; `unidades`, el índice y el texto de
    cada unidad. Una unidad sin emociones conserva su lugar y cuenta como cero en
    la inclinación del tramo. En una serie corta el tramo se achica, para que la
    línea no quede plana: abarca a lo sumo un tercio de sus unidades.
    """
    filas = []
    for serie, codigos in series.items():
        orden = 0
        for codigo in ordenar(codigos, momentos):
            for i, (indice, texto) in enumerate(unidades.get(codigo, ())):
                orden += 1
                filas.append(
                    (serie, orden, codigo, momentos.get(codigo, ""), indice, texto, i == 0)
                )
    tabla = pd.DataFrame(
        filas, columns=["serie", "orden", "codigo", "fecha", "unidad", "texto", "abre_texto"]
    )
    ubicadas = _ubicar(tabla, emociones)
    for columna, de_un_lado in (("euforia", "sube"), ("disforia", "baja")):
        sumas = ubicadas.groupby(["serie", "orden"])[de_un_lado].sum()
        tabla[columna] = [int(sumas.get(clave, 0)) for clave in _claves(tabla)]
    cantidades = ubicadas.groupby(["serie", "orden"]).size()
    tabla["n_emociones"] = [int(cantidades.get(clave, 0)) for clave in _claves(tabla)]
    saldo = (tabla["euforia"] - tabla["disforia"]).astype(float)
    tabla["tramo"] = 1
    tabla["inclinacion"] = saldo
    for _, propias in saldo.groupby(tabla["serie"], sort=False):
        tramo = _tramo(ventana, len(propias))
        tabla.loc[propias.index, "tramo"] = tramo
        tabla.loc[propias.index, "inclinacion"] = propias.rolling(
            tramo, center=True, min_periods=1
        ).mean()
    return Secuencia(tabla, ubicadas)


def de_todo(
    unidades: pd.DataFrame, emociones: pd.DataFrame, momentos: Mapping[str, str]
) -> Secuencia:
    """Una sola serie con todos los textos. `unidades` trae `codigo`, `unidad` y `texto`."""
    por_texto: dict[str, list[tuple[int, str]]] = {}
    for codigo, unidad, texto in zip(
        unidades["codigo"], unidades["unidad"], unidades["texto"], strict=True
    ):
        por_texto.setdefault(str(codigo), []).append((int(unidad), str(texto)))
    return armar({"todo": list(por_texto)}, por_texto, emociones, momentos)


def _tramo(ventana: int, total: int) -> int:
    """Largo efectivo del tramo: impar, para que tenga una unidad central."""
    tercio = total // 3
    return max(1, min(ventana, tercio - (tercio + 1) % 2))


def _claves(tabla: pd.DataFrame) -> list[tuple[str, int]]:
    return list(zip(tabla["serie"], tabla["orden"], strict=True))


def _ubicar(tabla: pd.DataFrame, emociones: pd.DataFrame) -> pd.DataFrame:
    """Una fila por emoción y serie, con su lugar y cuánto suma en cada polo."""
    lugares = tabla[["serie", "orden", "codigo", "unidad"]]
    if emociones.empty:
        vacias = [c for c in emociones.columns if c != "codigo"]
        return lugares.head(0).assign(
            **dict.fromkeys([*vacias, "altura", "sube", "baja", "intensidad_clara"])
        )
    salida = lugares.merge(
        emociones, left_on=["codigo", "unidad"], right_on=["codigo", "frase_idx"], how="inner"
    ).sort_values(["serie", "orden", "emocion_idx"], ignore_index=True)
    intensidad = salida.get("intensidad", pd.Series([None] * len(salida)))
    foria = salida.get("foria", pd.Series([None] * len(salida)))
    salida["intensidad_clara"] = intensidad.isin(list(ALTURAS))
    salida["altura"] = intensidad.map(ALTURAS).fillna(1).astype(int)
    salida["sube"] = salida["altura"].where(foria.isin(["euforico", "ambiforico"]), 0)
    salida["baja"] = salida["altura"].where(foria.isin(["disforico", "ambiforico"]), 0)
    return salida


def picos(unidades: pd.DataFrame, cuantos: int = 2) -> pd.DataFrame:
    """Los tramos más inclinados hacia cada polo en una serie, sin superponerlos.

    Devuelve `centro`, `desde`, `hasta`, `polo` e `inclinacion`, en el orden del
    texto. Un tramo sin inclinación no es un pico, y en los bordes no se buscan
    porque el promedio reúne menos unidades.
    """
    columnas = ["centro", "desde", "hasta", "polo", "inclinacion"]
    if unidades.empty:
        return pd.DataFrame(columns=columnas)
    medio = int(unidades["tramo"].iloc[0]) // 2
    enteros = unidades[unidades["orden"].between(1 + medio, len(unidades) - medio)]
    por_orden = dict(zip(enteros["orden"], enteros["inclinacion"], strict=True))
    elegidos: list[tuple[int, int, int, str, float]] = []
    for polo, signo in (("euforico", 1), ("disforico", -1)):
        candidatos = sorted(por_orden, key=lambda o: (-signo * por_orden[o], o))
        hallados = 0
        for centro in candidatos:
            if hallados == cuantos or signo * por_orden[centro] <= 0:
                break
            desde, hasta = centro - medio, centro + medio
            if any(desde <= e[2] and hasta >= e[1] for e in elegidos):
                continue
            elegidos.append((centro, desde, hasta, polo, por_orden[centro]))
            hallados += 1
    return pd.DataFrame(sorted(elegidos), columns=columnas)


def tabla_completa(secuencia: Secuencia) -> pd.DataFrame:
    """Todas las unidades, en orden, con sólo las emociones recibidas.

    Una fila por emoción. Una unidad sin ninguna ocupa una fila con esas columnas
    vacías, de modo que el texto se puede leer completo.
    """
    columnas = [c for c in COLUMNAS_EMOCION if c in secuencia.emociones]
    derecha = secuencia.emociones[["serie", "orden", *columnas, "sube", "baja"]]
    salida = secuencia.unidades.drop(columns=["abre_texto", "euforia", "disforia", "tramo"]).merge(
        derecha, on=["serie", "orden"], how="left"
    )
    salida["inclinacion"] = salida["inclinacion"].round(3)
    for columna in ("sube", "baja"):
        salida[columna] = salida[columna].astype("Int64")
    return salida.rename(
        columns={
            "inclinacion": "inclinacion_del_tramo",
            "sube": "altura_euforica",
            "baja": "altura_disforica",
            "experienciador_efectivo": "experienciador",
            "fuente_efectiva": "fuente",
        }
    )
