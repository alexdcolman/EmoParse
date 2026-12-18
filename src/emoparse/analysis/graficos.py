# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.analysis.graficos
#
#  Los datos de cada gráfico de los informes y los hechos que lo explican.
#
#  Cada función devuelve la tabla que se dibuja y los hechos que usa su
#  explicación en `knowledge/informes.json`: salen del mismo cálculo, así que el
#  texto no puede contradecir al dibujo. Si no alcanza para un gráfico, levanta
#  `NoAlcanza` con el motivo. No usa Streamlit ni Plotly.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

import pandas as pd

from emoparse.analysis import evolucion, redes, relaciones, valoraciones
from emoparse.analysis.hechos import FORIAS, agrupadas, frases, legible, lugares, puntas
from emoparse.analysis.informes import cuenta, enumerar, nombre, nombres, porcentaje

#: Con menos casos, un gráfico muestra casualidades.
MINIMO = 8
#: Con más unidades, una barra por emoción sería una mancha: se agrupan en bloques.
MAXIMO_UNIDADES = 400
_BLOQUES = 40
#: Cuentas que se dibujan: con más, los nombres se tapan.
MAXIMO_CUENTAS = 60
FORIAS_LEGIBLES = {
    "euforico": "eufórico",
    "disforico": "disfórico",
    "ambiforico": "ambifórico",
    "aforico": "afórico",
    "indeterminado": "sin foria clara",
}

Salida = tuple[Any, dict[str, Any]]


class NoAlcanza(ValueError):
    """Este gráfico no se puede hacer con estos textos. El mensaje dice por qué."""


def _hacen_falta(emociones: pd.DataFrame) -> None:
    if len(emociones) < MINIMO:
        raise NoAlcanza(f"hay menos de {MINIMO} emociones")


# ══════════════════════════════════════════════════════════════════════════════
#  Emociones
# ══════════════════════════════════════════════════════════════════════════════


def de_frecuencias(emociones: pd.DataFrame, cuantas: int = 12) -> Salida:
    """Cuántas veces aparece cada emoción, con su foria."""
    _hacen_falta(emociones)
    grupos = agrupadas(emociones, "emocion")
    if len(grupos) < 3:
        raise NoAlcanza("hay menos de tres emociones distintas")
    vistas = grupos[:cuantas]
    filas = [
        (legible(emocion), str(foria or ""), int(n))
        for emocion, propias in vistas
        for foria, n in propias["foria"].fillna("").value_counts().items()
    ]
    # Con dos en el primer lugar, nombrar una sola sería elegir por orden alfabético.
    primeras = [(e, g) for e, g in grupos if len(g) == len(grupos[0][1])]
    unicas = [g for _, g in grupos if len(g) == 1]
    mostradas = sum(len(g) for _, g in vistas)
    return pd.DataFrame(filas, columns=["emocion", "foria", "n"]), {
        "g_empatadas": cuenta(len(primeras)),
        "g_primeras": nombre(nombres([legible(e) for e, _ in primeras])),
        "g_primera_parte": porcentaje(
            len(primeras[0][1]), len(emociones), lugares(pd.concat([g for _, g in primeras]))
        ),
        "g_tipos": cuenta(len(grupos)),
        "g_tipos_vistos": cuenta(len(vistas)),
        "g_tipos_afuera": cuenta(len(grupos) - len(vistas)),
        "g_parte_vista": porcentaje(mostradas, len(emociones)),
        "g_unicas": cuenta(len(unicas), lugares(pd.concat(unicas)) if unicas else ()),
    }


def de_quien_que(emociones: pd.DataFrame, cuantos: int = 8, columnas: int = 7) -> Salida:
    """Cuántas veces se le atribuye cada emoción a cada experienciador."""
    _hacen_falta(emociones)
    quienes = agrupadas(emociones, "experienciador_efectivo")[:cuantos]
    if len(quienes) < 2:
        raise NoAlcanza("las emociones son de un solo experienciador")
    cuales = [e for e, _ in agrupadas(emociones, "emocion")[:columnas]]
    if len(cuales) < 2:
        raise NoAlcanza("hay una sola emoción")
    celdas = {}
    for quien, propias in quienes:
        for emocion in cuales:
            celdas[quien, emocion] = propias[propias["emocion"] == emocion]
    tabla = pd.DataFrame(
        [[len(celdas[q, e]) for e in cuales] for q, _ in quienes],
        index=[legible(q) for q, _ in quienes],
        columns=[legible(e) for e in cuales],
    )
    mayores = sorted(celdas.items(), key=lambda par: (-len(par[1]), par[0]))[:3]
    return tabla, {
        "g_combinaciones": enumerar(
            [
                (f"{legible(q)} con {legible(e)}", len(g), lugares(g))
                for (q, e), g in mayores
                if len(g) > 1
            ]
        ),
        "g_emociones_afuera": cuenta(len(emociones) - int(tabla.to_numpy().sum())),
    }


def de_evolucion(
    unidades: pd.DataFrame, emociones: pd.DataFrame, momentos: Mapping[str, str]
) -> Salida:
    """Todos los textos uno detrás del otro, en orden de fecha.

    Da la secuencia completa o, si es muy larga, una tabla con un bloque por fila.
    """
    _hacen_falta(emociones)
    if len(unidades) < 15:
        raise NoAlcanza("hay menos de quince unidades")
    secuencia = evolucion.de_todo(unidades, emociones, momentos)
    tabla = secuencia.unidades
    bloques = _en_bloques(tabla) if len(tabla) > MAXIMO_UNIDADES else None
    linea = tabla["inclinacion"] if bloques is None else bloques["saldo"]
    lados = [v > 0 for v in linea if abs(v) > 1e-9]
    tension = tabla[(tabla["euforia"] > 0) & (tabla["disforia"] > 0)]
    vacias = tabla[tabla["n_emociones"] == 0]
    return secuencia if bloques is None else bloques, {
        "g_bloque": cuenta(0 if bloques is None else round(bloques["unidades"].median())),
        "g_cambios": cuenta(sum(a != b for a, b in zip(lados, lados[1:], strict=False))),
        "g_tension": cuenta(len(tension), lugares(tension, "unidad")),
        "g_vacias": cuenta(len(vacias), lugares(vacias, "unidad")),
    }


def _en_bloques(tabla: pd.DataFrame) -> pd.DataFrame:
    """Parte la secuencia en bloques parejos, con el % de unidades que tiene cada lado."""
    bloque = (tabla["orden"] - 1) * _BLOQUES // len(tabla)
    grupos = tabla.assign(eu=tabla["euforia"] > 0, dis=tabla["disforia"] > 0).groupby(bloque)
    salida = pd.DataFrame(
        {
            "desde": grupos["orden"].min(),
            "hasta": grupos["orden"].max(),
            "fecha": grupos["fecha"].first().astype(str).str[:10],
            "unidades": grupos.size(),
            "euforicas": 100 * grupos["eu"].mean(),
            "disforicas": 100 * grupos["dis"].mean(),
        }
    )
    return salida.assign(saldo=salida["euforicas"] - salida["disforicas"])


# ══════════════════════════════════════════════════════════════════════════════
#  Dos grupos
# ══════════════════════════════════════════════════════════════════════════════


def _dos_tablas(
    codigos: Sequence[Sequence[str]], emociones: pd.DataFrame
) -> tuple[pd.DataFrame, pd.DataFrame]:
    a, b = (emociones[emociones["codigo"].isin(set(c))] for c in codigos)
    if min(len(a), len(b)) < MINIMO:
        raise NoAlcanza(f"alguno de los dos grupos tiene menos de {MINIMO} emociones")
    return a, b


def de_forias_frente(
    uno: tuple[str, Sequence[str]], otro: tuple[str, Sequence[str]], emociones: pd.DataFrame
) -> Salida:
    """Qué parte de las emociones de cada grupo tiene cada foria."""
    a, b = _dos_tablas((uno[1], otro[1]), emociones)
    filas = []
    hechos: dict[str, Any] = {}
    for letra, titulo, propias in (("a", uno[0], a), ("b", otro[0], b)):
        for foria in (*FORIAS_LEGIBLES, ""):
            n = int((propias["foria"].fillna("") == foria).sum())
            filas.append((titulo, foria, n, 100 * n / len(propias)))
        for foria in ("euforico", "disforico"):
            suyas = propias[propias["foria"] == foria]
            hechos[f"g_{letra}_{FORIAS[foria]}"] = porcentaje(
                len(suyas), len(propias), lugares(suyas)
            )
    return pd.DataFrame(filas, columns=["grupo", "foria", "n", "parte"]), hechos


def de_emociones_frente(
    uno: tuple[str, Sequence[str]],
    otro: tuple[str, Sequence[str]],
    emociones: pd.DataFrame,
    cuantas: int = 10,
) -> Salida:
    """Qué parte de las emociones de cada grupo es cada una, de la más a la menos frecuente."""
    a, b = _dos_tablas((uno[1], otro[1]), emociones)
    partes = pd.DataFrame(
        {
            "a": a["emocion"].value_counts(normalize=True),
            "b": b["emocion"].value_counts(normalize=True),
        }
    ).fillna(0.0)
    partes = partes.assign(suma=partes["a"] + partes["b"]).sort_index()
    partes = partes.sort_values("suma", ascending=False, kind="stable").head(cuantas)
    if len(partes) < 2:
        raise NoAlcanza("hay una sola emoción")
    distancia = (partes["a"] - partes["b"]).abs()
    cual = distancia.idxmax()
    sola = distancia[cual] > 0 and (distancia > distancia[cual] - 1e-9).sum() == 1
    en_a, en_b = a[a["emocion"] == cual], b[b["emocion"] == cual]
    tabla = (100 * partes[["a", "b"]]).rename(index=legible)
    return tabla, {
        "g_mayor": nombre(legible(cual) if sola else ""),
        "g_mayor_a": porcentaje(len(en_a), len(a), lugares(en_a)),
        "g_mayor_b": porcentaje(len(en_b), len(b), lugares(en_b)),
    }


# ══════════════════════════════════════════════════════════════════════════════
#  Posicionamientos
# ══════════════════════════════════════════════════════════════════════════════


def de_objetos(posiciones: pd.DataFrame, cuantos: int = 12) -> Salida:
    """Posiciones a favor y en contra de cada objeto."""
    if len(posiciones) < 5:
        raise NoAlcanza("hay menos de cinco posiciones")
    recuento = valoraciones.recuento(posiciones, "objeto_visible")
    if len(recuento) < 2:
        raise NoAlcanza("se valora un solo objeto")
    vistos = recuento.head(cuantos)
    disputados = list(vistos.index[(vistos["favorable"] > 0) & (vistos["desfavorable"] > 0)])
    suyas = posiciones[posiciones["objeto_visible"].isin(disputados)]
    return vistos, {
        "g_disputados": cuenta(len(disputados), frases(suyas)),
        "g_disputados_cuales": nombre(nombres([f"«{o}»" for o in disputados[:4]])),
        "g_objetos_afuera": cuenta(len(recuento) - len(vistos)),
    }


def de_acuerdos(posiciones: pd.DataFrame, actores: int = 8) -> Salida:
    """Pares de actores que valoran lo mismo, igual o al revés. Con más, no se leería."""
    tabla = valoraciones.posturas(posiciones) if len(posiciones) else pd.DataFrame()
    pares = (
        valoraciones.vinculos(valoraciones.principales(tabla, actores=actores))
        if not tabla.empty
        else pd.DataFrame()
    )
    if pares.empty:
        raise NoAlcanza("no hay dos actores que valoren lo mismo")

    def donde(elegidos: pd.DataFrame, columna: str) -> Any:
        tramos = [
            posiciones[
                posiciones["quien"].isin([p["uno"], p["otro"]])
                & posiciones["objeto_visible"].isin(p[columna])
            ]
            for p in elegidos.to_dict(orient="records")
        ]
        return frases(pd.concat(tramos)) if tramos else ()

    coinciden = pares[pares["coinciden"].map(len) > 0]
    enfrentan = pares[pares["se_enfrentan"].map(len) > 0]
    mixtos = coinciden[coinciden["se_enfrentan"].map(len) > 0]
    return pares, {
        "g_coinciden": cuenta(len(coinciden), donde(coinciden, "coinciden")),
        "g_enfrentan": cuenta(len(enfrentan), donde(enfrentan, "se_enfrentan")),
        "g_mixtos": cuenta(len(mixtos)),
        "g_mixtos_mas": cuenta(max(0, len(mixtos) - 3)),
        "g_actores_afuera": cuenta(len(tabla.columns) - len({*pares["uno"], *pares["otro"]})),
        "g_mixtos_cuales": nombre(
            nombres([f"{p.uno} con {p.otro}" for p in mixtos.head(3).itertuples(index=False)])
        ),
    }


# ══════════════════════════════════════════════════════════════════════════════
#  Circulación
# ══════════════════════════════════════════════════════════════════════════════


def de_tonos(vinculos: pd.DataFrame) -> Salida:
    """Con qué foria se contesta a cada foria."""
    tabla = relaciones.tonos(vinculos)
    if int(tabla.to_numpy().sum()) < 5:
        raise NoAlcanza("hay menos de cinco vínculos con emociones en los dos posts")
    cruces = tabla.stack()
    solo = int((cruces == cruces.max()).sum()) == 1
    desde, hacia = cruces.idxmax()
    iguales = vinculos[
        (vinculos["estado"] == relaciones.CAPTURADO)
        & (vinculos["foria_destino"] == desde)
        & (vinculos["foria"] == hacia)
    ]
    return tabla, {
        "g_desde": nombre(FORIAS_LEGIBLES.get(desde, str(desde))),
        "g_hacia": nombre(FORIAS_LEGIBLES.get(hacia, str(hacia))),
        "g_cruce": cuenta(len(iguales) if solo else 0, puntas(iguales) if solo else ()),
    }


def de_cuentas(vinculos: pd.DataFrame) -> Salida:
    """La red de cuentas que se contestan, se citan o se repostean, con sus comunidades."""
    entre = vinculos[
        (vinculos["quien"] != "")
        & (vinculos["quien_destino"] != "")
        & (vinculos["quien"] != vinculos["quien_destino"])
    ]
    cuentas = set(entre["quien"]) | set(entre["quien_destino"])
    if len(cuentas) < 3:
        raise NoAlcanza("hay menos de tres cuentas vinculadas entre sí")
    sumados = entre.groupby(["quien", "quien_destino"]).size().rename("peso").reset_index()
    sumados.columns = list(redes.VINCULO)
    sumados, medidas = redes.medir(sumados, dirigida=True)
    grupo = dict(zip(medidas["nodo"], medidas["comunidad"].astype(int), strict=True))
    cruzan = entre[
        [grupo[a] != grupo[b] for a, b in zip(entre["quien"], entre["quien_destino"], strict=True)]
    ]
    recibidos = entre["quien_destino"].value_counts()
    sola = int((recibidos == recibidos.max()).sum()) == 1
    central = recibidos.index[0] if sola else ""
    hacia = entre[entre["quien_destino"] == central]
    return redes.Red(sumados, medidas, {}), {
        "g_cuentas": cuenta(len(cuentas)),
        "g_cuentas_vistas": cuenta(min(len(cuentas), MAXIMO_CUENTAS)),
        "g_cuentas_afuera": cuenta(max(0, len(cuentas) - MAXIMO_CUENTAS)),
        "g_comunidades": cuenta(len(set(grupo.values()))),
        "g_central": nombre(central),
        "g_central_n": cuenta(len(hacia), puntas(hacia)),
        "g_cruzan": porcentaje(len(cruzan), len(entre), puntas(cruzan)),
    }
