# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.components.tab_evolucion
#
#  Evolución por polos: cómo se inclinan las emociones a lo largo de uno o
#  varios textos, en qué tramos llegan más lejos y la tabla que lo sostiene.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import html
from collections import defaultdict
from pathlib import Path

import pandas as pd
import streamlit as st

from emoparse.analysis import evolucion
from emoparse.app import data, recortes
from emoparse.app.components import _emofilter
from emoparse.app.components._seleccion import multiple
from emoparse.viz import foria
from emoparse.viz.evolucion import barras_por_polo

_TODO = "todo"
_INICIALES = 3

#: Maneras de armar las series que conviene ofrecer primero en corpus de posts.
_ORDEN_POSTS = ("hashtags", "hilos", "cuentas", "documentos")


def render(db_path: Path) -> None:
    """Dibuja las series elegidas, sus picos y la exportación."""
    emociones = data.get_emociones_filtrables(db_path)
    if emociones.empty:
        st.info("No hay emociones en estos textos.")
        return
    indice = recortes.indexar(db_path)
    series = _elegir_series(indice)
    if not series:
        st.info("Elegí al menos una serie.")
        return

    visibles = _emofilter.filter_panel(
        emociones[emociones["codigo"].isin({c for s in series.values() for c in s})], key="evo"
    )
    lugar = st.container()
    izquierda, derecha = st.columns(2, vertical_alignment="center")
    ventana = izquierda.slider(
        "Unidades que resume la línea",
        1,
        21,
        evolucion.VENTANA,
        2,
        key="evo_ventana",
        help="Cada punto promedia la unidad y las que la rodean. En textos cortos abarca a lo "
        "sumo un tercio de las unidades. Con 1, no resume nada.",
    )
    relativa = derecha.toggle(
        "Llevar todos al mismo largo",
        key="evo_relativa",
        help="Para comparar textos de distinta extensión.",
        disabled=len(series) < 2,
    )

    unidades: dict[str, list[tuple[int, str]]] = defaultdict(list)
    for codigo, posicion, texto in data.iter_all_frases(db_path):
        unidades[codigo].append((posicion, texto))
    secuencia = evolucion.armar(series, unidades, visibles, _momentos(db_path, indice), ventana)
    picos = {
        serie: evolucion.picos(propias)
        for serie, propias in secuencia.unidades.groupby("serie", sort=False)
    }
    nombres = data.codigo_labels(db_path)
    varios = any(len(s) > 1 for s in series.values())
    figura = barras_por_polo(
        secuencia,
        relativa=relativa and len(series) > 1,
        picos=picos,
        titulos=nombres if varios else None,
    )
    lugar.plotly_chart(
        figura,
        width="stretch",
        config={
            "displaylogo": False,
            "toImageButtonOptions": {"format": "png", "scale": 3, "filename": "evolucion"},
        },
    )
    lugar.caption(
        "La altura es 2 si la intensidad es alta y 1 si es baja o no es clara. La línea resta lo disfórico a lo "
        "eufórico y promedia el tramo: cerca del eje puede haber tensión entre los dos polos o "
        "ninguna emoción, y eso lo distinguen las barras."
    )
    _exportar(figura, secuencia, nombres)
    _listar_picos(secuencia, picos)


def _elegir_series(indice: recortes.Indice) -> dict[str, tuple[str, ...]]:
    """Cómo agrupar los textos y qué grupos mirar, con su nombre visible."""
    claves = [c for c in _ORDEN_POSTS if c in indice.facetas]
    if "cuentas" not in indice.facetas:
        claves = ["documentos"]
    claves += [c for c in indice.facetas if c not in claves]
    etiquetas = {c: indice.facetas[c].etiqueta for c in claves}
    if len(indice.codigos) > 1:
        etiquetas[_TODO] = "Todos juntos, por fecha"
    por = st.radio(
        "Comparar",
        list(etiquetas),
        format_func=etiquetas.__getitem__,
        horizontal=True,
        key="evo_por",
    )
    if por == _TODO:
        return {"Todos los textos": indice.codigos}
    faceta = indice.facetas[por]
    valores = list(faceta.textos)
    if por != "documentos":
        valores.sort(key=lambda v: (-len(faceta.textos[v]), faceta.nombre(v)))
    elegidos = multiple(
        faceta.etiqueta, valores, inicial=_INICIALES, key=f"evo_{por}", nombre=faceta.nombre
    )
    repetidos = {
        n
        for n in map(faceta.nombre, elegidos)
        if len([v for v in elegidos if faceta.nombre(v) == n]) > 1
    }
    series = {}
    for valor in elegidos:
        nombre = faceta.nombre(valor)
        textos = tuple(c for c in indice.codigos if c in faceta.textos[valor])
        series[f"{nombre} ({valor})" if nombre in repetidos else nombre] = textos
    return series


def _momentos(db_path: Path, indice: recortes.Indice) -> dict[str, str]:
    """Fecha de cada texto, con la hora en los posts."""
    contexto = data.get_post_contexto(db_path)
    if contexto.empty:
        return dict(indice.fechas)
    horas = zip(contexto["codigo"].astype(str), contexto["fecha"], strict=True)
    return {**indice.fechas, **{c: str(f) for c, f in horas if f}}


def _exportar(figura: object, secuencia: evolucion.Secuencia, nombres: dict[str, str]) -> None:
    """Tabla con las unidades completas y gráfico interactivo."""
    texto, tabla, grafico = st.columns([2.4, 1, 1], vertical_alignment="center")
    texto.caption(
        f"La tabla lleva las {len(secuencia.unidades)} unidades completas y en orden, con las "
        f"{len(secuencia.emociones)} emociones que muestra el gráfico."
    )

    def como_csv() -> bytes:
        salida = evolucion.tabla_completa(secuencia)
        salida.insert(3, "titulo", salida["codigo"].map(lambda c: nombres.get(c, "")))
        return salida.to_csv(index=False).encode("utf-8-sig")

    tabla.download_button(
        "Exportar tabla",
        como_csv,
        "evolucion.csv",
        "text/csv",
        type="primary",
        width="stretch",
        on_click="ignore",
        key="evo_csv",
    )
    grafico.download_button(
        "Exportar gráfico",
        lambda: figura.to_html(include_plotlyjs=True).encode("utf-8"),  # type: ignore[attr-defined]
        "evolucion.html",
        "text/html",
        width="stretch",
        on_click="ignore",
        key="evo_html",
        help="Página interactiva que se abre sin conexión. Para una imagen, usá la cámara que "
        "aparece arriba a la derecha del gráfico.",
    )


def _listar_picos(secuencia: evolucion.Secuencia, picos: dict[str, pd.DataFrame]) -> None:
    """Los tramos numerados en el gráfico, con sus textos y emociones."""
    if all(p.empty for p in picos.values()):
        return
    st.markdown("### Tramos más inclinados")
    st.caption("Los números son los del gráfico.")
    for serie, propios in picos.items():
        if propios.empty:
            continue
        if len(picos) > 1:
            st.markdown(f"##### {html.escape(serie)}")
        unidades = secuencia.unidades[secuencia.unidades["serie"] == serie]
        emociones = secuencia.emociones[secuencia.emociones["serie"] == serie]
        por_unidad = dict(list(emociones.groupby("orden")))
        for numero, pico in enumerate(propios.itertuples(index=False), start=1):
            hacia = "hacia lo eufórico" if pico.polo == "euforico" else "hacia lo disfórico"
            cuales = (
                f"Unidad {pico.centro}"
                if pico.desde == pico.hasta
                else f"Unidades {pico.desde} a {pico.hasta}"
            )
            with st.expander(f"{numero}. {cuales}, {hacia}"):
                tramo = unidades[unidades["orden"].between(pico.desde, pico.hasta)]
                st.markdown(
                    "".join(
                        _unidad(u.orden, u.texto, por_unidad.get(u.orden))
                        for u in tramo.itertuples(index=False)
                    ),
                    unsafe_allow_html=True,
                )


def _unidad(orden: int, texto: str, emociones: pd.DataFrame | None) -> str:
    """Una unidad del tramo con las emociones que tiene."""
    marcas = ""
    if emociones is not None:
        marcas = ", ".join(
            f"<span style='color:{foria.color(e.foria)};'>{html.escape(str(e.tipo_emocion))}"
            f"</span> ({html.escape(str(e.experienciador_efectivo or 'sin experienciador'))})"
            for e in emociones.itertuples(index=False)
        )
    cuerpo = " ".join(html.escape(texto).split())
    return (
        f"<div class='ep-unidad'><span>{orden}</span><div>{cuerpo}"
        f"{f'<div class=ep-unidad-emociones>{marcas}</div>' if marcas else ''}</div></div>"
    )
