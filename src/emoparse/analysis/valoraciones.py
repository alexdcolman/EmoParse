# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.analysis.valoraciones
#
#  Lectura de las posiciones valorativas de una corrida: quién valora, qué
#  referentes intervienen en un objeto y con qué emociones coincide.
#
#  La orientación no es la foria: se puede valorar a favor con bronca hacia otro.
#  Ninguna función de este módulo las convierte una en otra.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from itertools import combinations

import pandas as pd

ORIENTACIONES = {
    "favorable": "A favor",
    "desfavorable": "En contra",
    "ambivalente": "Ambivalente",
    "indeterminada": "Indeterminada",
}
RESPONSABLES = {
    "enunciador": "Quien enuncia",
    "otro_actor": "Otra voz",
    "indeterminado": "Sin determinar",
    "no_resuelto": "Sin determinar",
}
SIN_NOMBRE = "sin determinar"

_ARTICULOS = frozenset("el la los las lo un una unos unas".split())
_ENLACES = frozenset("de del el la los las y e".split())
#: Palabras que no dicen de qué se habla.
VACIAS = _ARTICULOS | frozenset("de del al a en y e o u que se su sus por para con es lo".split())


def plegar(valor: object) -> str:
    """Palabras en minúscula, sin tildes ni puntuación, para comparar nombres."""
    texto = unicodedata.normalize("NFKD", str(valor or "").replace("_", " "))
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return " ".join(re.findall(r"\w+", texto.lower()))


def clave_objeto(objeto: object) -> str:
    """Igual para dos objetos que sólo difieren en artículo, tildes o mayúsculas."""
    palabras = plegar(objeto).split()
    while palabras and palabras[0] in _ARTICULOS:
        palabras.pop(0)
    return " ".join(palabras)


def completar(
    posiciones: pd.DataFrame,
    enunciadores: Mapping[str, str],
    grupos: Mapping[str, str] | None = None,
) -> pd.DataFrame:
    """Suma quién valora, por su nombre, y el objeto con una sola forma visible.

    Si alguien agrupó el objeto, esa forma es el nombre del grupo.
    """
    salida = posiciones.copy()
    salida["quien"] = [
        (enunciadores.get(str(codigo)) or RESPONSABLES["enunciador"])
        if responsable == "enunciador"
        else (fuente or SIN_NOMBRE)
        for codigo, responsable, fuente in zip(
            salida["codigo"], salida["responsable"], salida["fuente"], strict=True
        )
    ]
    salida["clave"] = salida["objeto"].map(clave_objeto)
    formas = salida.groupby("clave")["objeto"].agg(lambda s: s.value_counts().index[0])
    salida["grupo"] = [(grupos or {}).get(c) for c in salida["clave"]]
    salida["objeto_visible"] = salida["grupo"].fillna(salida["clave"].map(formas))
    return salida


def intervienen(objetos: Iterable[str], nombres: Iterable[str]) -> dict[str, set[str]]:
    """Referente → objetos que lo nombran, completo o por el apellido.

    Que un referente intervenga en un objeto no dice que sea él lo valorado: en
    «que alguien vote a Milei» se valora un acto.
    """
    plegados = {o: f" {plegar(o)} " for o in set(objetos)}
    salida: dict[str, set[str]] = {}
    for nombre in set(nombres):
        palabras = plegar(nombre).split()
        if not palabras or len("".join(palabras)) < 3:
            continue
        formas = [" ".join(palabras)]
        if len(palabras) in (2, 3) and not _ENLACES & set(palabras) and len(palabras[-1]) > 3:
            formas.append(palabras[-1])
        hallados = {o for o, texto in plegados.items() if any(f" {f} " in texto for f in formas)}
        if hallados:
            salida[nombre] = hallados
    return salida


def recuento(posiciones: pd.DataFrame, por: str) -> pd.DataFrame:
    """Cantidad de posiciones por orientación para cada valor de `por`."""
    tabla = pd.crosstab(posiciones[por], posiciones["orientacion"])
    tabla = tabla.reindex(columns=list(ORIENTACIONES), fill_value=0)
    return tabla.assign(total=tabla.sum(axis=1)).sort_values(
        "total", ascending=False, kind="stable"
    )


# ══════════════════════════════════════════════════════════════════════════════
#  Coincidencias y conflictos
# ══════════════════════════════════════════════════════════════════════════════


def posturas(posiciones: pd.DataFrame) -> pd.DataFrame:
    """Orientación de cada actor sobre cada objeto que valoran dos o más.

    Filas, objetos; columnas, actores; 1 a favor, -1 en contra, 0 las dos por
    igual. Sólo cuentan las posiciones orientadas y con responsable conocido.
    """
    utiles = posiciones[
        posiciones["orientacion"].isin(["favorable", "desfavorable"])
        & (posiciones["quien"] != SIN_NOMBRE)
    ]
    if utiles.empty:
        return pd.DataFrame()
    signo = utiles["orientacion"].map({"favorable": 1, "desfavorable": -1})
    tabla = (
        utiles.assign(signo=signo)
        .pivot_table(index="objeto_visible", columns="quien", values="signo", aggfunc="sum")
        .map(lambda v: v if pd.isna(v) else (v > 0) - (v < 0))
    )
    compartidos = tabla[tabla.notna().sum(axis=1) >= 2]
    return compartidos.dropna(axis=1, how="all")


def principales(tabla: pd.DataFrame, *, actores: int, objetos: int | None = None) -> pd.DataFrame:
    """Los actores con más objetos compartidos y los objetos que más de ellos valoran."""
    por_actor = tabla.notna().sum().sort_values(ascending=False, kind="stable")
    elegida = tabla[[c for c in tabla.columns if c in set(por_actor.index[:actores])]]
    cuantos = elegida.notna().sum(axis=1).sort_values(ascending=False, kind="stable")
    return elegida.loc[cuantos[cuantos >= 2].index[:objetos]]


def vinculos(tabla: pd.DataFrame) -> pd.DataFrame:
    """Pares de actores con los objetos en que coinciden y en que se enfrentan."""
    filas = []
    for uno, otro in combinations(tabla.columns, 2):
        producto = (tabla[uno] * tabla[otro]).dropna()
        coinciden = tuple(producto.index[producto > 0])
        se_enfrentan = tuple(producto.index[producto < 0])
        if coinciden or se_enfrentan:
            filas.append((uno, otro, coinciden, se_enfrentan))
    salida = pd.DataFrame(filas, columns=["uno", "otro", "coinciden", "se_enfrentan"])
    peso = salida["coinciden"].map(len) + salida["se_enfrentan"].map(len)
    return salida.loc[peso.sort_values(ascending=False, kind="stable").index].reset_index(drop=True)


# ══════════════════════════════════════════════════════════════════════════════
#  Emoción y posición
# ══════════════════════════════════════════════════════════════════════════════


def _lugares(texto: str, frases: Sequence[tuple[int, str]]) -> list[tuple[int, int, int]]:
    """Dónde empieza y termina cada frase en el texto de la unidad."""
    originales = [i for i, c in enumerate(texto) if not c.isspace()]
    compacto = "".join(texto[i] for i in originales)
    salida, cursor = [], 0
    for indice, frase in frases:
        buscada = re.sub(r"\s+", "", frase)
        inicio = compacto.find(buscada, cursor) if buscada else -1
        if inicio >= 0:
            cursor = inicio + len(buscada)
            salida.append((indice, originales[inicio], originales[cursor - 1] + 1))
    return salida


def frases_de(
    texto: str, frases: Sequence[tuple[int, str]], tramos: Sequence[Sequence[int]]
) -> list[int]:
    """Frases de la corrida donde cae la evidencia; si no se ubica, todas las de la unidad."""
    halladas = [
        indice
        for indice, desde, hasta in _lugares(texto, frases)
        if any(desde < fin and hasta > inicio for inicio, fin in tramos)
    ]
    return halladas or [indice for indice, _ in frases]


def cruzar(
    posiciones: pd.DataFrame, emociones: pd.DataFrame, *, mismo_actor: bool = False
) -> pd.DataFrame:
    """Pares de emoción y posición que comparten frase.

    `posiciones` trae `frases`, las de su evidencia, y `emociones`, el rol y el
    nombre de quien siente. Con `mismo_actor`, sólo si siente quien valora.
    """
    if posiciones.empty or emociones.empty:
        return pd.DataFrame(columns=["codigo", "frase_idx", "emocion", "orientacion"])
    pares = posiciones.explode("frases").merge(
        emociones, left_on=["codigo", "frases"], right_on=["codigo", "frase_idx"]
    )
    if mismo_actor:
        coincide = [
            rol == "enunciador"
            if responsable == "enunciador"
            else bool(fuente) and _mismo_nombre(fuente, siente)
            for responsable, fuente, rol, siente in zip(
                pares["responsable"],
                pares["fuente"],
                pares["rol_experienciador"],
                pares["experienciador_efectivo"],
                strict=True,
            )
        ]
        pares = pares[coincide]
    return pares.reset_index(drop=True)


def _mismo_nombre(uno: object, otro: object) -> bool:
    a, b = plegar(uno).split(), plegar(otro).split()
    return bool(a and b) and (a == b or (a[-1] == b[-1] and (set(a) <= set(b) or set(b) <= set(a))))


def tabla_cruzada(pares: pd.DataFrame) -> pd.DataFrame:
    """Emociones por orientación. Cada celda cuenta frases, no pares.

    Una frase con dos posiciones a favor y una misma emoción cuenta una vez.
    """
    unicas = pares.drop_duplicates(["codigo", "frase_idx", "emocion", "orientacion"])
    tabla = pd.crosstab(unicas["emocion"], unicas["orientacion"])
    presentes = [o for o in ORIENTACIONES if o in tabla.columns]
    orden = tabla.sum(axis=1).sort_values(ascending=False, kind="stable").index
    return tabla.loc[orden, presentes]
