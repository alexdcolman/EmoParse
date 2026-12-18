# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.analysis.hechos
#
#  Los hechos con que se escriben los informes: cada uno con sus unidades.
#
#  Cada función recibe tablas ya leídas y devuelve hechos con nombre. Los
#  nombres son los que usan las plantillas de `knowledge/informes.json`. No usa
#  Streamlit.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from typing import Any

import pandas as pd

from emoparse.analysis import evolucion, marcas, relaciones
from emoparse.analysis import valoraciones as posiciones_
from emoparse.analysis.informes import (
    Hecho,
    Lugar,
    Parte,
    cuenta,
    enumerar,
    nombre,
    nombres,
    porcentaje,
    unicos,
)

FORIAS = {
    "euforico": "euforicas",
    "disforico": "disforicas",
    "ambiforico": "ambiforicas",
    "aforico": "aforicas",
}
_ADJETIVO = {"euforico": "eufóricas", "disforico": "disfóricas"}
#: Lo que se lee de cada emoción; sirve para que una tabla vacía tenga la misma forma.
_COLUMNAS = (
    *("codigo", "frase_idx", "emocion_idx", "foria", "intensidad", "dominio"),
    *("experienciador_efectivo", "fuente_efectiva", "rol_experienciador"),
)
#: Con menos emociones que éstas, un grupo no se describe.
MINIMO_GRUPO = 8
#: Cuántos elementos se nombran en cada enumeración.
_PRIMEROS = 5


# ══════════════════════════════════════════════════════════════════════════════
#  Utilidades
# ══════════════════════════════════════════════════════════════════════════════


def lugares(tabla: pd.DataFrame, indice: str = "frase_idx") -> tuple[Lugar, ...]:
    return unicos(zip(tabla["codigo"], tabla[indice], strict=True))


def legible(valor: object) -> str:
    return str(valor or "").replace("_", " ").strip()


def _frecuentes(tabla: pd.DataFrame, columna: str, cuantos: int = _PRIMEROS) -> Hecho:
    """Los valores más repetidos, con sus unidades. Los empates, por orden alfabético."""
    grupos = agrupadas(tabla, columna)
    return enumerar([(legible(v), len(g), lugares(g)) for v, g in grupos[:cuantos]])


def agrupadas(tabla: pd.DataFrame, columna: str) -> list[tuple[str, pd.DataFrame]]:
    """Una tabla por valor, de la más larga a la más corta. Los vacíos quedan afuera."""
    utiles = tabla[tabla[columna].fillna("").astype(str).str.strip() != ""]
    grupos = [(str(v), g) for v, g in utiles.groupby(columna, sort=True)]
    return sorted(grupos, key=lambda par: -len(par[1]))


def _fecha(valor: object) -> str:
    """Día/mes/año, o vacío si no hay una fecha completa."""
    texto = str(valor or "")[:10]
    momento = pd.to_datetime(texto, errors="coerce", format="%Y-%m-%d")
    return "" if pd.isna(momento) else f"{momento.day}/{momento.month}/{momento.year}"


def _periodo(unidades: pd.DataFrame) -> str:
    fechas = sorted(f for f in unidades["fecha"].astype(str).str[:10].unique() if _fecha(f))
    if not fechas:
        return ""
    if fechas[0] == fechas[-1]:
        return f"del {_fecha(fechas[0])}"
    return f"del {_fecha(fechas[0])} al {_fecha(fechas[-1])}"


def preparar(emociones: pd.DataFrame) -> pd.DataFrame:
    """Suma `emocion`: la canónica, o la que escribió el modelo si no se normalizó."""
    if emociones.empty:
        return pd.DataFrame(columns=[*_COLUMNAS, "emocion"])
    canonica = emociones.get("tipo_emocion_canonico", emociones["tipo_emocion"])
    return emociones.assign(
        emocion=[
            c if isinstance(c, str) and c.strip() else str(cruda)
            for c, cruda in zip(canonica, emociones["tipo_emocion"], strict=True)
        ]
    )


# ══════════════════════════════════════════════════════════════════════════════
#  Corpus y emociones
# ══════════════════════════════════════════════════════════════════════════════


def del_corpus(unidades: pd.DataFrame, control: Mapping[str, int]) -> dict[str, Any]:
    """Qué se está describiendo y cuánto falta para que esté completo."""
    return {
        "textos": cuenta(unidades["codigo"].nunique()),
        "unidades": cuenta(len(unidades)),
        "periodo": nombre(_periodo(unidades)),
        "pendientes": cuenta(int(control.get("pendientes", 0))),
        "errores": cuenta(int(control.get("errores", 0))),
    }


def de_emociones(
    unidades: pd.DataFrame, emociones: pd.DataFrame, objetadas: Sequence[Lugar] = ()
) -> dict[str, Any]:
    """Cuáles hay, quién las siente, ante qué y cómo se reparten."""
    total = len(emociones)
    con = lugares(emociones) if total else ()
    hechos: dict[str, Any] = {
        "emociones": cuenta(total, con),
        "con_emocion": cuenta(len(con), con),
        "parte_con_emocion": porcentaje(len(con), len(unidades), con),
        "objetadas": cuenta(len(objetadas), objetadas),
        "frecuentes": _frecuentes(emociones, "emocion") if total else enumerar([]),
        "dominios": _frecuentes(emociones, "dominio", 3) if total else enumerar([]),
        "fuentes": _por_fuente(emociones) if total else [],
        "experienciadores": _por_experienciador(emociones) if total else [],
        "tramos": [],
    }
    for foria, plural in FORIAS.items():
        propias = emociones[emociones["foria"] == foria] if total else emociones
        hechos[plural] = cuenta(len(propias), lugares(propias) if total else ())
        hechos[f"parte_{plural}"] = porcentaje(
            len(propias), total, lugares(propias) if total else ()
        )
    for columna, valores in {
        "rol_experienciador": ("enunciador", "colectivo", "enunciatario", "otro"),
        "modo_semiotizacion": ("dicha", "mostrada", "sostenida"),
        "tipo_atribucion": ("auto_atribucion", "hetero_atribucion"),
        "intensidad": ("alta",),
        "estatuto_realizacion": ("no_realizada",),
    }.items():
        for valor in valores:
            propias = (
                emociones[emociones[columna] == valor]
                if total and columna in emociones
                else emociones.head(0)
            )
            donde = lugares(propias) if len(propias) else ()
            hechos[f"{valor}"] = cuenta(len(propias), donde)
            hechos[f"parte_{valor}"] = porcentaje(len(propias), total, donde)
            if columna == "rol_experienciador":
                malas = propias[propias["foria"] == "disforico"] if len(propias) else propias
                hechos[f"{valor}_disforicas"] = porcentaje(
                    len(malas), len(propias), lugares(malas) if len(malas) else ()
                )
    return hechos


def _por_fuente(emociones: pd.DataFrame) -> list[dict[str, Hecho]]:
    salida = []
    for fuente, propias in agrupadas(emociones, "fuente_efectiva")[:_PRIMEROS]:
        salida.append(
            {
                "fuente": nombre(legible(fuente)),
                "fuente_n": cuenta(len(propias), lugares(propias)),
                "fuente_emociones": _frecuentes(propias, "emocion", 3),
                **_balance(propias, "fuente"),
            }
        )
    return salida


def _por_experienciador(emociones: pd.DataFrame) -> list[dict[str, Hecho]]:
    salida = []
    for quien, propias in agrupadas(emociones, "experienciador_efectivo")[:_PRIMEROS]:
        salida.append(
            {
                "quien": nombre(legible(quien)),
                "quien_n": cuenta(len(propias), lugares(propias)),
                "quien_emociones": _frecuentes(propias, "emocion", 3),
                "quien_fuentes": _frecuentes(propias, "fuente_efectiva", 2),
                **_balance(propias, "quien"),
            }
        )
    return salida


def _balance(propias: pd.DataFrame, prefijo: str) -> dict[str, Hecho]:
    """Cantidades a cada lado y el porcentaje del lado que predomina."""
    buenas, malas = (propias[propias["foria"] == f] for f in _ADJETIVO)
    mayor, adjetivo = (buenas, "eufóricas") if len(buenas) > len(malas) else (malas, "disfóricas")
    return {
        f"{prefijo}_euforicas": cuenta(len(buenas), lugares(buenas)),
        f"{prefijo}_disforicas": cuenta(len(malas), lugares(malas)),
        f"{prefijo}_parte": porcentaje(len(mayor), len(propias), lugares(mayor)),
        f"{prefijo}_lado": nombre(adjetivo),
    }


def de_la_evolucion(
    unidades: pd.DataFrame, emociones: pd.DataFrame, momentos: Mapping[str, str]
) -> dict[str, Any]:
    """Los tramos más inclinados hacia cada polo, con todos los textos en orden de fecha."""
    if emociones.empty or len(unidades) < 15:
        return {"tramos": []}
    titulos = dict(zip(unidades["codigo"], unidades["titulo"], strict=True))
    secuencia = evolucion.de_todo(unidades, emociones, momentos)
    tabla = secuencia.unidades.set_index("orden", drop=False)
    salida = []
    for pico in evolucion.picos(secuencia.unidades, 1).itertuples(index=False):
        tramo = tabla.loc[pico.desde : pico.hasta]
        propias = secuencia.emociones[
            secuencia.emociones["orden"].between(pico.desde, pico.hasta)
            & (secuencia.emociones["foria"] == pico.polo)
        ]
        centro = tabla.loc[pico.centro]
        cuando = _fecha(centro["fecha"])
        salida.append(
            {
                "tramo_polo": nombre("eufórico" if pico.polo == "euforico" else "disfórico"),
                "tramo_unidades": cuenta(len(tramo), lugares(tramo, "unidad")),
                "tramo_donde": nombre(
                    f"alrededor de «{titulos.get(centro['codigo'], centro['codigo'])}»"
                    + (f", del {cuando}" if cuando else "")
                ),
                "tramo_emociones": _frecuentes(propias, "emocion", 3),
            }
        )
    return {"tramos": salida}


# ══════════════════════════════════════════════════════════════════════════════
#  Grupos
# ══════════════════════════════════════════════════════════════════════════════


def de_los_grupos(
    grupos: Mapping[str, Sequence[str]], unidades: pd.DataFrame, emociones: pd.DataFrame
) -> dict[str, Any]:
    """Cada grupo de textos por separado. `grupos`: nombre visible → códigos."""
    salida = []
    for grupo, codigos in grupos.items():
        propias = emociones[emociones["codigo"].isin(set(codigos))]
        if len(propias) < MINIMO_GRUPO:
            continue
        suyas = unidades[unidades["codigo"].isin(set(codigos))]
        salida.append(
            {
                "grupo": nombre(legible(grupo)),
                "grupo_textos": cuenta(suyas["codigo"].nunique()),
                "grupo_n": cuenta(len(propias), lugares(propias)),
                "grupo_emociones": _frecuentes(propias, "emocion", 3),
                **_balance(propias, "grupo"),
            }
        )
    salida.sort(key=lambda g: -g["grupo_n"].valor)
    return {"grupos": salida[:8], "grupos_chicos": cuenta(len(grupos) - len(salida))}


def de_una_comparacion(
    uno: tuple[str, Sequence[str]],
    otro: tuple[str, Sequence[str]],
    unidades: pd.DataFrame,
    emociones: pd.DataFrame,
) -> dict[str, Any]:
    """Dos grupos frente a frente, y en qué difieren más de lo que explicaría el azar."""
    en_los_dos = set(uno[1]) & set(otro[1])
    hechos: dict[str, Any] = {"en_los_dos": cuenta(len(en_los_dos), [(c, 0) for c in en_los_dos])}
    tablas = []
    for letra, (titulo, codigos) in (("a", uno), ("b", otro)):
        propias = emociones[emociones["codigo"].isin(set(codigos))]
        suyas = unidades[unidades["codigo"].isin(set(codigos))]
        tablas.append(propias)
        con = lugares(propias) if len(propias) else ()
        hechos |= {
            f"{letra}": nombre(titulo),
            f"{letra}_textos": cuenta(suyas["codigo"].nunique()),
            f"{letra}_unidades": cuenta(len(suyas)),
            f"{letra}_n": cuenta(len(propias), con),
            f"{letra}_parte_con_emocion": porcentaje(len(con), len(suyas), con),
            f"{letra}_frecuentes": _frecuentes(propias, "emocion"),
            f"{letra}_fuentes": _frecuentes(propias, "fuente_efectiva", 3),
            f"{letra}_quienes": _frecuentes(propias, "experienciador_efectivo", 3),
        }
    rasgos = (
        ("foria", FORIAS, "emociones {}"),
        ("rol_experienciador", {"enunciador": "que siente quien enuncia"}, "emociones {}"),
        ("modo_semiotizacion", {"dicha": "dichas", "mostrada": "mostradas"}, "emociones {}"),
        ("intensidad", {"alta": "de intensidad alta"}, "emociones {}"),
        ("emocion", None, "{}"),
    )
    diferencias = []
    mirados = 0
    for columna, valores, forma in rasgos:
        if any(columna not in t for t in tablas):
            continue
        presentes = valores or {
            v: legible(v) for v in pd.concat([t[columna] for t in tablas]).dropna().unique() if v
        }
        mirados += len(presentes)
        for valor, texto in presentes.items():
            fila = _diferencia(tablas[0], tablas[1], columna, valor)
            if fila:
                visible = {"euforicas": "eufóricas", "disforicas": "disfóricas"}.get(texto, texto)
                diferencias.append((fila[0], {"rasgo": nombre(forma.format(visible)), **fila[1]}))
    diferencias.sort(key=lambda d: -d[0])
    elegidas = [d for _, d in diferencias[:6]]
    for d in elegidas:
        d["donde_mas"] = nombre(uno[0] if d["en_a"].valor > d["en_b"].valor else otro[0])
    return hechos | {"diferencias": elegidas, "rasgos_mirados": cuenta(mirados)}


def _diferencia(
    a: pd.DataFrame, b: pd.DataFrame, columna: str, valor: str
) -> tuple[float, dict[str, Hecho]] | None:
    """Diferencia de proporciones, si supera dos errores estándar y hay casos suficientes.

    Es una guía para leer: las emociones de un mismo texto no son independientes.
    """
    if min(len(a), len(b)) < 20:
        return None
    en_a, en_b = a[a[columna] == valor], b[b[columna] == valor]
    if len(en_a) + len(en_b) < 8:
        return None
    pa, pb = len(en_a) / len(a), len(en_b) / len(b)
    junta = (len(en_a) + len(en_b)) / (len(a) + len(b))
    error = (junta * (1 - junta) * (1 / len(a) + 1 / len(b))) ** 0.5
    if not error or abs(pa - pb) < 2 * error:
        return None
    return abs(pa - pb) / error, {
        "en_a": porcentaje(len(en_a), len(a), lugares(en_a)),
        "en_b": porcentaje(len(en_b), len(b), lugares(en_b)),
    }


# ══════════════════════════════════════════════════════════════════════════════
#  Posicionamientos
# ══════════════════════════════════════════════════════════════════════════════


def frases(tabla: pd.DataFrame) -> tuple[Lugar, ...]:
    """Las frases de la corrida donde cae la evidencia."""
    return unicos(
        (c, u) for c, suyas in zip(tabla["codigo"], tabla["frases"], strict=True) for u in suyas
    )


def de_posiciones(
    posiciones: pd.DataFrame, interviene: Mapping[str, set[str]], sin_analizar: int = 0
) -> dict[str, Any]:
    """Qué se valora, quién lo hace y quiénes coinciden o se enfrentan.

    `interviene` da, por referente, los objetos que lo involucran.
    """
    hechos: dict[str, Any] = {"unidades_sin_analizar": cuenta(sin_analizar)}
    total = len(posiciones)
    for orientacion, clave in (
        ("favorable", "a_favor"),
        ("desfavorable", "en_contra"),
        ("ambivalente", "ambivalentes"),
    ):
        propias = posiciones[posiciones["orientacion"] == orientacion] if total else posiciones
        donde = frases(propias) if len(propias) else ()
        hechos[clave] = cuenta(len(propias), donde)
        hechos[f"parte_{clave}"] = porcentaje(len(propias), total, donde)
    if not total:
        vacios = ("objetos", "involucrados", "valoradores", "coincidencias", "conflictos")
        return (
            hechos
            | dict.fromkeys(vacios, [])
            | {"posiciones": cuenta(0), "sin_revisar": cuenta(0), "n_objetos": cuenta(0)}
        )
    sin_revisar = posiciones[posiciones["revision"] == "sin_revisar"]
    objetos = agrupadas(posiciones, "objeto_visible")
    tabla = posiciones_.posturas(posiciones)
    pares = (
        posiciones_.vinculos(posiciones_.principales(tabla, actores=40))
        if not tabla.empty
        else pd.DataFrame(columns=["uno", "otro", "coinciden", "se_enfrentan"])
    )
    return hechos | {
        "posiciones": cuenta(total, frases(posiciones)),
        "sin_revisar": cuenta(len(sin_revisar), frases(sin_revisar)),
        "n_objetos": cuenta(len(objetos)),
        "objetos": [_objeto(o, g) for o, g in objetos[:8] if len(g) > 1],
        "involucrados": _involucrados(posiciones, interviene, len(objetos)),
        "valoradores": _valoradores(posiciones),
        "coincidencias": _pares(pares, posiciones, "coinciden"),
        "conflictos": _pares(pares, posiciones, "se_enfrentan"),
    }


def _objeto(objeto: str, propias: pd.DataFrame) -> dict[str, Hecho]:
    presentes = []
    for orientacion, como in (
        ("favorable", "a favor"),
        ("desfavorable", "en contra"),
        ("ambivalente", "a favor y en contra a la vez"),
    ):
        grupo = propias[propias["orientacion"] == orientacion]
        if len(grupo):
            presentes.append((grupo, como))
    partes: list[Parte] = []
    for i, (grupo, como) in enumerate(presentes):
        union = "" if i == 0 else (" y " if i == len(presentes) - 1 else ", ")
        partes += [Parte(union), *cuenta(len(grupo), frases(grupo)).partes]
        partes.append(Parte(f" {como}"))
    return {
        "objeto": nombre(objeto),
        "objeto_balance": Hecho(len(presentes), tuple(partes)),
        "objeto_n": cuenta(len(propias), frases(propias)),
        "objeto_quienes": cuenta(propias["quien"].nunique()),
    }


def _involucrados(
    posiciones: pd.DataFrame, interviene: Mapping[str, set[str]], total: int
) -> list[dict[str, Hecho]]:
    salida = []
    for referente, objetos in interviene.items():
        propias = posiciones[posiciones["objeto_visible"].isin(objetos)]
        distintos = propias["objeto_visible"].nunique()
        if distintos < 2:
            continue
        salida.append(
            {
                "referente": nombre(legible(referente)),
                "referente_objetos": cuenta(distintos, frases(propias)),
                "referente_parte": porcentaje(distintos, total, frases(propias)),
            }
        )
    return sorted(salida, key=lambda r: -r["referente_objetos"].valor)[:_PRIMEROS]


def _valoradores(posiciones: pd.DataFrame) -> list[dict[str, Hecho]]:
    salida = []
    conocidos = posiciones[posiciones["quien"] != posiciones_.SIN_NOMBRE]
    for quien, propias in agrupadas(conocidos, "quien")[:_PRIMEROS]:
        if len(propias) < 2:
            continue
        fila = {
            "valorador": nombre(quien),
            "valorador_n": cuenta(len(propias), frases(propias)),
        }
        for orientacion, clave in (("favorable", "apoya"), ("desfavorable", "rechaza")):
            grupo = propias[propias["orientacion"] == orientacion]
            fila[clave] = enumerar(
                [(f"«{o}»", len(g), frases(g)) for o, g in agrupadas(grupo, "objeto_visible")[:3]]
            )
        salida.append(fila)
    return salida


def _pares(pares: pd.DataFrame, posiciones: pd.DataFrame, columna: str) -> list[dict[str, Hecho]]:
    salida = []
    for par in pares.to_dict(orient="records"):
        objetos = list(par[columna])
        if not objetos:
            continue
        propias = posiciones[
            posiciones["objeto_visible"].isin(objetos)
            & posiciones["quien"].isin([par["uno"], par["otro"]])
        ]
        salida.append(
            {
                "uno": nombre(par["uno"]),
                "otro": nombre(par["otro"]),
                "par_n": cuenta(len(objetos), frases(propias)),
                "par_objetos": nombre(nombres([f"«{o}»" for o in objetos[:4]])),
            }
        )
    return sorted(salida, key=lambda p: -p["par_n"].valor)[:_PRIMEROS]


# ══════════════════════════════════════════════════════════════════════════════
#  Circulación
# ══════════════════════════════════════════════════════════════════════════════


def de_circulacion(
    posts: Mapping[str, Mapping[str, Any]],
    entidades: pd.DataFrame,
    reencuadres: Mapping[str, str],
    nombre_de_uso: Mapping[str, Mapping[str, str]],
) -> dict[str, Any]:
    """Cuentas, vínculos, tono de las respuestas, reencuadres y marcas.

    `reencuadres` da, por post que cita, qué hace con lo citado; `nombre_de_uso`,
    el nombre visible de los usos de cada tipo de marca.
    """
    vinculos = relaciones.internas(posts)
    propios = [p for p in posts.values() if str(p.get("texto") or "").strip()]
    cuentas = pd.Series([str(p.get("autor_handle") or "") for p in propios], dtype=object)
    por_cuenta: dict[str, list[Lugar]] = defaultdict(list)
    for codigo, post in posts.items():
        if str(post.get("texto") or "").strip():
            por_cuenta[str(post.get("autor_handle") or "")].append((codigo, 0))
    activas = sorted(por_cuenta.items(), key=lambda par: (-len(par[1]), par[0]))[:_PRIMEROS]
    hechos: dict[str, Any] = {
        "posts": cuenta(len(propios)),
        "cuentas": cuenta(cuentas.nunique()),
        "mas_activas": enumerar([(c, len(v), v) for c, v in activas]),
        "vinculos": cuenta(len(vinculos), _origenes(vinculos)),
    }
    for tipo, clave in (("respuesta", "respuestas"), ("cita", "citas"), ("reposteo", "reposteos")):
        grupo = vinculos[vinculos["tipo"] == tipo]
        hechos[clave] = cuenta(len(grupo), _origenes(grupo))
    falta = vinculos[vinculos["estado"] == relaciones.FALTA]
    hechos["destinos_que_faltan"] = cuenta(len(falta), _origenes(falta))

    con_tono = vinculos[
        (vinculos["estado"] == relaciones.CAPTURADO)
        & (vinculos["foria"] != relaciones.SIN_EMOCIONES)
        & (vinculos["foria_destino"] != relaciones.SIN_EMOCIONES)
    ]
    iguales = con_tono[con_tono["foria"] == con_tono["foria_destino"]]
    hechos["con_tono"] = cuenta(len(con_tono), puntas(con_tono))
    hechos["mismo_tono"] = porcentaje(len(iguales), len(con_tono), puntas(iguales))
    for desde, hacia, clave in (
        ("euforico", "disforico", "enojo_ante_festejo"),
        ("disforico", "euforico", "festejo_ante_enojo"),
    ):
        cruce = con_tono[(con_tono["foria_destino"] == desde) & (con_tono["foria"] == hacia)]
        hechos[clave] = cuenta(len(cruce), puntas(cruce))

    cruzadas = relaciones.entre_cuentas(vinculos[vinculos["quien"] != vinculos["quien_destino"]])
    hechos["pares_de_cuentas"] = [
        {
            "cuenta": nombre(p.quien),
            "cuenta_destino": nombre(p.quien_destino),
            "par_vinculos": cuenta(
                int(p.vinculos),
                puntas(
                    vinculos[
                        (vinculos["quien"] == p.quien)
                        & (vinculos["quien_destino"] == p.quien_destino)
                    ]
                ),
            ),
        }
        for p in cruzadas.head(_PRIMEROS).itertuples(index=False)
        if p.vinculos > 1
    ]
    por_uso: dict[str, list[Lugar]] = defaultdict(list)
    for codigo, operacion in reencuadres.items():
        por_uso[operacion].append((codigo, 0))
    hechos["analizadas"] = cuenta(len(reencuadres), [(c, 0) for c in reencuadres])
    hechos["reencuadres"] = enumerar(
        [(o, len(v), v) for o, v in sorted(por_uso.items(), key=lambda par: (-len(par[1]), par[0]))]
    )
    hechos["marcas"] = _marcas(entidades, len(propios), nombre_de_uso)
    return hechos


def _origenes(vinculos: pd.DataFrame) -> list[Lugar]:
    """Sólo los posts con texto: un reposteo puro no tiene unidad que leer."""
    con_texto = vinculos[vinculos["texto"].str.strip() != ""]
    return [(c, 0) for c in con_texto["origen"]]


def puntas(vinculos: pd.DataFrame) -> list[Lugar]:
    """Los dos posts de cada vínculo, uno detrás del otro."""
    salida: list[Lugar] = []
    for v in vinculos.itertuples(index=False):
        salida += [(v.destino, 0)] if v.texto_destino.strip() else []
        salida += [(v.origen, 0)] if v.texto.strip() else []
    return salida


def _marcas(
    entidades: pd.DataFrame, posts: int, nombre_de_uso: Mapping[str, Mapping[str, str]]
) -> list[dict[str, Hecho]]:
    if entidades.empty:
        return []
    salida = []
    for fila in marcas.resumen(entidades, posts).itertuples(index=False):
        propias = entidades[entidades["tipo"] == fila.tipo]
        usos = nombre_de_uso.get(fila.tipo, {})
        frecuentes = [
            (usos.get(u, legible(u)).lower(), len(g), lugares(g, "unit_idx"))
            for u, g in agrupadas(propias, "uso")[:3]
        ]
        salida.append(
            {
                "marca": nombre(marcas.TIPOS[fila.tipo]),
                "marca_n": cuenta(len(propias), lugares(propias, "unit_idx")),
                "marca_parte": porcentaje(fila.posts, posts, lugares(propias, "unit_idx")),
                "marca_principales": _frecuentes_visibles(propias),
                "marca_usos": enumerar(frecuentes),
            }
        )
    return salida


def _frecuentes_visibles(propias: pd.DataFrame) -> Hecho:
    grupos = agrupadas(propias, "visible")[:3]
    return enumerar([(v, len(g), lugares(g, "unit_idx")) for v, g in grupos])


# ══════════════════════════════════════════════════════════════════════════════
#  Asociaciones
# ══════════════════════════════════════════════════════════════════════════════


def de_asociaciones(
    reglas: Sequence[Mapping[str, Any]],
    posiciones: pd.DataFrame,
    interviene: Mapping[str, set[str]],
    emociones: pd.DataFrame,
) -> dict[str, Any]:
    """Relaciones que vale la pena mirar, según `knowledge/asociaciones.json`.

    Señala, no interpreta: que alguien valore lo mismo de dos maneras puede ser
    una contradicción, un cambio en el tiempo o un error del análisis.
    """
    if posiciones.empty:
        return {"asociaciones": []}
    conocidas = posiciones[
        (posiciones["quien"] != posiciones_.SIN_NOMBRE)
        & posiciones["orientacion"].isin(["favorable", "desfavorable"])
    ]
    buscar = {
        "mismo_objeto": _divididos,
        "mismo_referente": _referente_partido,
        "par_de_objetos": _par_de_objetos,
        "emocion_contraria": _emocion_contraria,
    }
    salida = []
    for regla in reglas:
        if not regla.get("activa", True):
            continue
        for texto, donde in buscar[regla["tipo"]](regla, conocidas, interviene, emociones)[:4]:
            salida.append(
                {
                    "asociacion": nombre(texto),
                    "asociacion_frases": cuenta(len(unicos(donde)), donde),
                    "asociacion_nombre": nombre(regla["nombre"]),
                }
            )
    return {"asociaciones": salida}


def _lados(propias: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame]:
    return (
        propias[propias["orientacion"] == "favorable"],
        propias[propias["orientacion"] == "desfavorable"],
    )


def _divididos(regla, posiciones, interviene, emociones) -> list[tuple[str, tuple[Lugar, ...]]]:
    del interviene, emociones
    salida = []
    for (quien, objeto), propias in posiciones.groupby(["quien", "objeto_visible"], sort=True):
        si, no = _lados(propias)
        if len(si) and len(no):
            texto = regla["texto"].format(quien=quien, objeto=objeto)
            salida.append((texto, frases(propias)))
    return salida


def _referente_partido(
    regla, posiciones, interviene, emociones
) -> list[tuple[str, tuple[Lugar, ...]]]:
    del emociones
    salida = []
    for referente, objetos in sorted(interviene.items()):
        ligadas = posiciones[posiciones["objeto_visible"].isin(objetos)]
        for quien, propias in ligadas.groupby("quien", sort=True):
            si, no = _lados(propias)
            apoya = [
                o for o in dict.fromkeys(si["objeto_visible"]) if o not in set(no["objeto_visible"])
            ]
            rechaza = [
                o for o in dict.fromkeys(no["objeto_visible"]) if o not in set(si["objeto_visible"])
            ]
            if apoya and rechaza:
                texto = regla["texto"].format(
                    quien=quien,
                    referente=legible(referente),
                    a_favor=apoya[0],
                    en_contra=rechaza[0],
                )
                elegidas = propias[propias["objeto_visible"].isin([apoya[0], rechaza[0]])]
                salida.append((texto, frases(elegidas)))
    return salida


def _par_de_objetos(
    regla, posiciones, interviene, emociones
) -> list[tuple[str, tuple[Lugar, ...]]]:
    """Quien apoya algo de una lista y rechaza algo de la otra."""
    del interviene, emociones

    def nombra(tabla: pd.DataFrame, palabras: Sequence[str]) -> pd.DataFrame:
        buscadas = [f" {posiciones_.plegar(p)} " for p in palabras]
        plegados = [f" {posiciones_.plegar(o)} " for o in tabla["objeto_visible"]]
        return tabla[[any(b in o for b in buscadas) for o in plegados]]

    salida = []
    for quien, propias in posiciones.groupby("quien", sort=True):
        si, no = _lados(propias)
        apoya, rechaza = nombra(si, regla["a_favor"]), nombra(no, regla["en_contra"])
        if len(apoya) and len(rechaza):
            texto = regla["texto"].format(
                quien=quien,
                a_favor=apoya["objeto_visible"].iloc[0],
                en_contra=rechaza["objeto_visible"].iloc[0],
            )
            salida.append((texto, frases(pd.concat([apoya, rechaza]))))
    return salida


def _emocion_contraria(
    regla, posiciones, interviene, emociones
) -> list[tuple[str, tuple[Lugar, ...]]]:
    """Quien valora a favor en una frase donde siente algo disfórico, o al revés."""
    del interviene
    if emociones.empty:
        return []
    pares = posiciones_.cruzar(posiciones, emociones, mismo_actor=True)
    if pares.empty:
        return []
    contrarios = pares[
        ((pares["orientacion"] == "favorable") & (pares["foria"] == "disforico"))
        | ((pares["orientacion"] == "desfavorable") & (pares["foria"] == "euforico"))
    ]
    salida = []
    for (quien, objeto), propias in contrarios.groupby(["quien", "objeto"], sort=True):
        emocion = legible(propias["emocion"].iloc[0])
        a_favor = propias["orientacion"].iloc[0] == "favorable"
        texto = regla["texto"].format(
            quien=quien,
            objeto=objeto,
            emocion=emocion,
            valora="a favor" if a_favor else "en contra",
        )
        salida.append((texto, lugares(propias)))
    return salida
