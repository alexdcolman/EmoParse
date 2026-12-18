# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.components.tab_red
#
#  Redes: primero se elige qué une a los puntos y después se lee quiénes
#  forman cada comunidad y qué publicaron. Se calcula sobre los textos a la
#  vista, salvo el parecido de contenido y el seguimiento entre cuentas, que
#  guardan `emoparse network` y `emoparse follows`.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import hashlib
import html
import textwrap
from collections.abc import Mapping
from pathlib import Path

import pandas as pd
import streamlit as st

from emoparse.analysis import redes
from emoparse.analysis import valoraciones as analisis_posiciones
from emoparse.app import data
from emoparse.app.components import _posts
from emoparse.app.components._emofilter import filtro_plegado
from emoparse.network import simulacro_similarity as sim
from emoparse.network.metrics import NetworkUnavailableError
from emoparse.viz import network_charts

INTERACCION, CONTENIDO, HISTORIA, POSICIONES = (
    "Interacción",
    "Contenido",
    "Historia emocional",
    "Posiciones",
)
_EXPLICACION = {
    INTERACCION: "Une a las cuentas por lo que hacen entre sí. Dos que discuten mucho quedan "
    "cerca: estar unidas no quiere decir que estén de acuerdo.",
    CONTENIDO: "Une posts que dicen cosas parecidas, aunque usen otras palabras.",
    HISTORIA: "Une emociones que cuentan lo mismo: quién siente, qué siente y ante qué. Los "
    "textos pueden no compartir ni una palabra.",
    POSICIONES: "Une a los actores que valoran los mismos objetos de la misma manera. Cuentan las "
    "coincidencias menos los enfrentamientos.",
}
_TIPOS = {
    "reply": ("Respuestas", "Una cuenta le responde a otra."),
    "qt": ("Citas", "Una cuenta cita a otra."),
    "rt": ("Reposteos", "Una cuenta repostea a otra."),
    "mention": ("Menciones", "Una cuenta nombra a otra con @."),
    "follow": ("Seguimiento", "Una cuenta sigue a otra, al momento de la captura."),
    "hashtag_co": ("Hashtags", "Dos hashtags aparecen en un mismo post."),
}
_COMPONENTES = {
    "experienciador": "Quién siente",
    "tipo_emocion": "Qué siente",
    "fuente": "Ante qué",
    "semas_experienciador": "Rasgos de quien siente",
    "semas_fuente": "Rasgos de la fuente",
    "mediador": "Mediador",
    "verificador_normativo": "Verificador normativo",
    "verificador_observacional": "Verificador observacional",
    "operador_modificacion": "Operador de modificación",
    "polaridad": "Polaridad",
    "foria": "Foria",
    "intensidad": "Intensidad",
    "dominancia": "Dominancia",
    "tipo_configuracion": "Configuración",
}
#: A partir de acá, comparar emociones tarda: se pide confirmación.
_MUCHAS = 4000


def render(db_path: Path, original: Path) -> None:
    """Elige el vínculo, dibuja la red y abre sus comunidades."""
    posts = data.get_posts(db_path)
    opciones = [HISTORIA, POSICIONES] if posts.empty else list(_EXPLICACION)
    une = (
        st.segmented_control("Qué une a los puntos", opciones, default=opciones[0], key="red_une")
        or opciones[0]
    )
    st.caption(_EXPLICACION[une])
    emociones, filtradas = filtro_plegado(
        db_path,
        key="red",
        ayuda="Elige qué emociones se comparan."
        if une == HISTORIA
        else "Elige qué emociones se cuentan en cada comunidad. La red no cambia.",
    )
    unidades = data.get_unidades(db_path)
    try:
        resultado = {
            INTERACCION: lambda: _interaccion(db_path, original, posts),
            CONTENIDO: lambda: _contenido(original, posts),
            HISTORIA: lambda: _historia(emociones, unidades),
            POSICIONES: lambda: _posiciones(db_path, original),
        }[une]()
        if resultado is None:
            return
        red, textos, nombres, rotulos = resultado
        detalle = redes.publicaciones(red, unidades, emociones)
        _dibujo(red, textos, nombres, rotulos)
    except (ImportError, NetworkUnavailableError):
        st.info("Falta el componente de redes. Se instala así, en la carpeta del proyecto:")
        st.code('pip install -e ".[network]"', language="bash")
        return
    _comunidades(red, detalle, emociones, rotulos, filtradas, une == HISTORIA)
    _importancia(red)


@st.cache_data(show_spinner=False, max_entries=16)
def _medir(vinculos: pd.DataFrame, dirigida: bool) -> tuple[pd.DataFrame, pd.DataFrame]:
    return redes.medir(vinculos, dirigida=dirigida)


@st.cache_data(show_spinner="Comparando emociones…", max_entries=8)
def _comparar(
    _emociones: pd.DataFrame, huella: str, componentes: tuple[str, ...], parecido: float
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """`huella` reemplaza a la tabla, que tiene columnas que no se pueden usar como clave."""
    vinculos = redes.vinculos_de_historia(_emociones, componentes, parecido)
    return redes.medir(vinculos, dirigida=False)


# ══════════════════════════════════════════════════════════════════════════════
#  Qué une a los puntos
# ══════════════════════════════════════════════════════════════════════════════

#: Red, texto de cada punto, si llevan nombre escrito y rótulo de cada comunidad.
Resultado = tuple[redes.Red, dict[str, str], bool, dict[int, str]]


def _interaccion(db_path: Path, original: Path, posts: pd.DataFrame) -> Resultado | None:
    marcas = data.get_marcas(db_path)
    por_tipo = {
        tipo: redes.vinculos_de_interaccion(posts, marcas, tipo)
        for tipo in _TIPOS
        if tipo != "follow"
    }
    por_tipo["follow"] = redes.entre(
        data.get_red_aristas(original, "follow"), posts["autor_handle"]
    )
    presentes = [t for t in _TIPOS if not por_tipo[t].empty]
    if not presentes:
        st.info("En estos textos ninguna cuenta se vincula con otra que también esté en el corpus.")
        return None
    tipo = (
        st.segmented_control(
            "Tipo de vínculo",
            presentes,
            default=presentes[0],
            format_func=lambda t: _TIPOS[t][0],
            key="red_tipo",
        )
        or presentes[0]
    )
    st.caption(_TIPOS[tipo][1])
    vinculos, medidas = _medir(por_tipo[tipo], tipo != "hashtag_co")
    nodos = list(medidas["nodo"])
    if tipo == "hashtag_co":
        red = redes.Red(vinculos, medidas, redes.detras_de_hashtags(marcas, nodos))
        vinculos = vinculos.assign(
            origen="#" + vinculos["origen"], destino="#" + vinculos["destino"]
        )
        red = redes.Red(
            vinculos,
            medidas.assign(nodo="#" + medidas["nodo"]),
            {f"#{n}": v for n, v in red.detras.items()},
        )
    else:
        red = redes.Red(vinculos, medidas, redes.detras_de_cuentas(posts, nodos))
    textos = dict(zip(posts["post_id"].astype(str), posts["texto"].fillna(""), strict=True))
    globos = {}
    for nodo, lugares in red.detras.items():
        propios = [textos[c] for c, _ in lugares if textos.get(c, "").strip()]
        cuantos = f"Posts a la vista: {len(propios)}" if propios else "Sin posts a la vista"
        globos[nodo] = "<br>".join(
            [f"<b>{html.escape(nodo)}</b>", cuantos, *(_globo(t, 130) for t in propios[:3])]
        )
    return red, globos, True, _rotular(red)


def _contenido(original: Path, posts: pd.DataFrame) -> Resultado | None:
    vinculos = data.get_red_aristas(original, "semantico")
    if vinculos.empty:
        st.info(
            "Comparar contenidos necesita un modelo de lenguaje pequeño que no viene con el "
            "tablero. Se calcula una vez, desde la terminal, y después aparece acá:"
        )
        st.code(
            'pip install -e ".[network,embeddings]"\n'
            f"emoparse network --db '{original}' --graphs '' --semantico",
            language="bash",
        )
        return None
    vinculos, medidas = _medir(redes.entre(vinculos, posts["post_id"]), False)
    if vinculos.empty:
        st.info("Entre estos textos no hay dos que se parezcan lo suficiente.")
        return None
    red = redes.Red(vinculos, medidas, {n: [(n, None)] for n in medidas["nodo"]})
    globos = {
        str(p.post_id): f"<b>{html.escape(str(p.autor_handle))}</b><br>{_globo(p.texto, 260)}"
        for p in posts.itertuples(index=False)
    }
    from emoparse.network.embeddings import terminos_por_comunidad

    terminos = terminos_por_comunidad(posts, red.comunidades, top=4)
    rotulos = {
        int(f.comunidad): f"{f.comunidad}: {f.terminos or 'sin palabras propias'}"
        for f in terminos.itertuples(index=False)
    }
    return red, globos, False, rotulos


def _historia(emociones: pd.DataFrame, unidades: pd.DataFrame) -> Resultado | None:
    if emociones.empty:
        st.info("No hay emociones para comparar.")
        return None
    posibles = [c for c in _COMPONENTES if c in sim.componentes_disponibles(emociones)]
    izquierda, derecha = st.columns([2.4, 1], gap="large")
    elegidos = izquierda.multiselect(
        "Qué se compara",
        posibles,
        default=[c for c in sim.COMPONENTES_DEFAULT if c in posibles],
        format_func=_COMPONENTES.__getitem__,
        key="red_componentes",
        help="Quién siente, qué siente y ante qué pesan una vez y media cada uno.",
    )
    parecido = derecha.slider(
        "Parecido mínimo",
        0.3,
        1.0,
        sim.UMBRAL_DEFAULT,
        0.05,
        key="red_parecido",
        help="1 exige que coincida todo lo que se compara.",
    )
    if not elegidos:
        st.info("Elegí al menos una cosa para comparar.")
        return None
    if len(emociones) > _MUCHAS and not st.toggle(
        f"Comparar las {len(emociones)} emociones; puede tardar un minuto", key="red_muchas"
    ):
        return None
    huella = hashlib.sha256(emociones.astype(str).to_csv().encode("utf-8")).hexdigest()
    vinculos, medidas = _comparar(emociones, huella, tuple(elegidos), parecido)
    if vinculos.empty:
        st.info("Ningún par llega a ese parecido. Probá con un mínimo más bajo.")
        return None
    detras: dict[str, list[tuple[str, int | None]]] = {}
    globos = {}
    textos = dict(
        zip(
            zip(unidades["codigo"], unidades["unidad"], strict=True), unidades["texto"], strict=True
        )
    )
    for fila in emociones.to_dict(orient="records"):
        clave = sim.clave_simulacro(fila)
        detras[clave] = [(str(fila["codigo"]), int(fila["frase_idx"]))]
        globos[clave] = (
            f"<b>{_globo(sim.describir_simulacro(fila), 200)}</b><br>"
            f"{_globo(textos.get(detras[clave][0], ''), 220)}"
        )
    red = redes.Red(vinculos, medidas, detras)
    st.caption(
        f"Emociones con alguna parecida: {len(medidas)} de {len(emociones)}. Las demás no aparecen."
    )
    cuentan = redes.resumen_de_historia(emociones, red.comunidades)
    return red, globos, False, {c: f"{c}: {t}" for c, t in cuentan.items()}


def _posiciones(db_path: Path, original: Path) -> Resultado | None:
    from emoparse.app.components.tab_valoraciones import cargar

    posiciones = cargar(db_path, original)
    if posiciones is None:
        return None
    tabla = analisis_posiciones.posturas(posiciones)
    if not tabla.empty:
        tabla = analisis_posiciones.principales(tabla, actores=60)
    pares = analisis_posiciones.vinculos(tabla) if not tabla.empty else pd.DataFrame()
    vinculos = redes.vinculos_de_posiciones(pares)
    if vinculos.empty:
        st.info(
            "Ningún par de actores coincide más de lo que se enfrenta. Si cada uno nombra los "
            "objetos a su manera, juntalos en «Revisar, Objetos»."
        )
        return None
    vinculos, medidas = _medir(vinculos, False)
    compartidas = posiciones[
        posiciones["objeto_visible"].isin(tabla.index) & posiciones["quien"].isin(medidas["nodo"])
    ]
    detras: dict[str, list[tuple[str, int | None]]] = {}
    globos = {}
    for quien, propias in compartidas.groupby("quien"):
        detras[str(quien)] = [
            (str(p.codigo), int(i)) for p in propias.itertuples(index=False) for i in p.frases
        ]
        valora = [
            f"{analisis_posiciones.ORIENTACIONES[o]}: {html.escape(_corto(str(obj), 60))}"
            for obj, o in dict.fromkeys(
                zip(propias["objeto_visible"], propias["orientacion"], strict=True)
            )
        ]
        globos[str(quien)] = "<br>".join([f"<b>{html.escape(str(quien))}</b>", *valora[:6]])
    red = redes.Red(vinculos, medidas, detras)
    return red, globos, True, _rotular(red)


def _rotular(red: redes.Red) -> dict[int, str]:
    """Nombra cada comunidad por sus dos puntos más importantes."""
    rotulos = {}
    orden = red.medidas.sort_values("pagerank", ascending=False, kind="stable")
    for comunidad, grupo in orden.groupby("comunidad"):
        primeros = [_corto(str(n), 26) for n in grupo["nodo"].head(2)]
        resto = f" y {len(grupo) - 2} más" if len(grupo) > 2 else ""
        rotulos[int(comunidad)] = f"{comunidad}: {', '.join(primeros)}{resto}"
    return rotulos


def _corto(texto: str, largo: int) -> str:
    return textwrap.shorten(" ".join(texto.split()), largo, placeholder="…")


def _globo(texto: object, largo: int) -> str:
    """Texto recortado y en renglones, para leerlo al pasar el cursor."""
    return "<br>".join(html.escape(r) for r in textwrap.wrap(_corto(str(texto or ""), largo), 56))


# ══════════════════════════════════════════════════════════════════════════════
#  Lectura
# ══════════════════════════════════════════════════════════════════════════════


def _dibujo(
    red: redes.Red, textos: Mapping[str, str], nombres: bool, rotulos: Mapping[int, str]
) -> None:
    total = len(red.medidas)
    visibles = min(total, network_charts.MAX_PUNTOS)
    st.caption(
        f"Puntos: {total}. Vínculos: {len(red.vinculos)}. Comunidades: "
        f"{red.medidas['comunidad'].nunique()}. El tamaño indica importancia en la red; al pasar "
        "el cursor se ve el texto."
        + (f" Se dibujan los {visibles} más importantes." if visibles < total else "")
    )
    colores = {c: _corto(r, 60) for c, r in rotulos.items()}
    st.plotly_chart(
        network_charts.red(
            red.vinculos, red.medidas, detalle=textos, nombres=nombres, comunidades=colores
        ),
        width="stretch",
        config={"displaylogo": False},
    )


def _comunidades(
    red: redes.Red,
    detalle: pd.DataFrame,
    emociones: pd.DataFrame,
    rotulos: Mapping[int, str],
    filtradas: bool,
    de_historia: bool,
) -> None:
    """Emociones y publicaciones de cada comunidad."""
    st.markdown("### Comunidades")
    st.caption(
        "Grupos de puntos más unidos entre sí que con el resto. Los arma un algoritmo a partir de "
        "los vínculos: conviene leer las publicaciones antes de ponerles nombre."
    )
    emocional = (
        redes.perfil_de_historia(emociones, red.comunidades)
        if de_historia
        else redes.perfil(detalle, emociones)
    )
    mayores = list(red.medidas["comunidad"].value_counts().index[:12])
    if not emocional.empty:
        vista = emocional[emocional["comunidad"].isin(mayores)]
        vista = vista.assign(rotulo=[_corto(rotulos[c], 60) for c in vista["comunidad"]])
        st.plotly_chart(
            network_charts.composicion(vista, "rotulo", "emociones"),
            width="stretch",
            config={"displaylogo": False},
        )
        if filtradas:
            st.caption("Sólo se cuentan las emociones que cumplen los filtros.")
    elegida = st.selectbox(
        "Leer una comunidad",
        sorted(rotulos),
        format_func=rotulos.__getitem__,
        # Otra red numera otras comunidades: la elección no se conserva.
        key=f"red_comunidad_{'|'.join(rotulos.values())[:200]}",
    )
    propias = emocional[emocional["comunidad"] == elegida]
    if not propias.empty:
        cuentas = propias.groupby("emocion", sort=False)["n"].sum().sort_values(ascending=False)
        st.markdown(
            "**Emociones más frecuentes.** "
            + ", ".join(f"{e.replace('_', ' ')} ({n})" for e, n in cuentas.head(8).items())
        )
    publicadas = detalle[detalle["comunidad"] == elegida]
    izquierda, derecha = st.columns([4, 1.3], vertical_alignment="bottom")
    izquierda.markdown(f"**Publicaciones: {len(publicadas)}**")
    with derecha:
        _posts.exportar(
            detalle.assign(nombre=[rotulos[c] for c in detalle["comunidad"]]),
            "publicaciones_por_comunidad.csv",
            "red_exportar",
            "Exportar todas",
            ancho="stretch",
        )
    if publicadas.empty:
        st.caption("Ninguna de estas cuentas tiene posts a la vista.")
        return
    vista = publicadas.iloc[_posts.pagina(len(publicadas), f"red_pagina_{rotulos[elegida]}")]
    _posts.mostrar(
        [
            _posts.ficha(
                p.quien or p.codigo,
                p.fecha or "",
                html.escape(p.texto),
                datos=(p.emociones.replace("_", " "),),
            )
            for p in vista.itertuples(index=False)
        ]
    )


def _importancia(red: redes.Red) -> None:
    """Medidas de cada punto, plegadas."""
    with st.expander("Medidas de cada punto"):
        st.caption(
            "Importancia: cuánto llega a ese punto desde otros que también son importantes "
            "(PageRank). Intermediación: cuántas veces está en el camino más corto entre otros dos."
        )
        columnas = {
            "nodo": "Punto",
            "comunidad": "Comunidad",
            "grado_in": "Recibe",
            "grado_out": "Emite",
            "grado_total": "Vínculos",
            "pagerank": "Importancia",
            "intermediacion": "Intermediación",
        }
        tabla = red.medidas.dropna(axis=1, how="all")
        tabla = tabla[[c for c in columnas if c in tabla]].rename(columns=columnas)
        st.dataframe(
            tabla,
            width="stretch",
            hide_index=True,
            column_config={
                c: st.column_config.NumberColumn(format="%.3f")
                for c in ("Importancia", "Intermediación")
            },
        )
