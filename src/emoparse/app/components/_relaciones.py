"""Lectura de vínculos entre posts: con qué tono, entre quiénes y qué dice cada uno."""

from __future__ import annotations

import html

import pandas as pd
import streamlit as st

from emoparse.analysis import relaciones as analisis
from emoparse.app.components import _posts
from emoparse.viz import network_charts

_VERBO = {
    "respuesta": "le responde a",
    "cita": "cita a",
    "reposteo": "repostea a",
    "raíz del hilo": "participa en el hilo que abrió",
    "respuesta anterior": "está en el hilo, más abajo de",
}


def elegir_tipos(relaciones: pd.DataFrame, key: str) -> pd.DataFrame:
    """Filtro por tipo de vínculo, si hay más de uno."""
    cuentas = relaciones["tipo"].value_counts()
    if len(cuentas) < 2:
        return relaciones
    elegidos = st.pills(
        "Tipo de vínculo",
        list(cuentas.index),
        selection_mode="multi",
        format_func=lambda t: f"{t.capitalize()} ({cuentas[t]})",
        key=f"{key}_tipos",
    )
    return relaciones[relaciones["tipo"].isin(elegidos)] if elegidos else relaciones


def mostrar_tonos(relaciones: pd.DataFrame) -> None:
    """Cuadro de foria contra foria. Cuenta vínculos, no posts."""
    tabla = analisis.tonos(relaciones)
    st.markdown("### Con qué tono se contesta")
    if tabla.empty:
        st.caption("No hay vínculos con emociones en los dos posts.")
        return
    st.caption(
        f"Se cuentan {int(tabla.to_numpy().sum())} vínculos con emociones en las dos puntas. La "
        "foria de un post es la más frecuente entre sus emociones."
    )
    st.plotly_chart(network_charts.tonos(tabla), width="stretch", config={"displaylogo": False})


def leer(relaciones: pd.DataFrame, key: str, archivo: str) -> None:
    """Los dos posts de cada vínculo, uno al lado del otro."""
    izquierda, derecha = st.columns([4, 1.3], vertical_alignment="bottom")
    izquierda.markdown(f"### Leer los vínculos ({len(relaciones)})")
    with derecha:
        _posts.exportar(relaciones, archivo, f"{key}_exportar", ancho="stretch")
    opciones = ["Todos", "Con distinta foria", "Con la misma foria"]
    cuales = st.segmented_control(
        "Mostrar", opciones, default="Todos", key=f"{key}_cuales", label_visibility="collapsed"
    )
    if cuales in opciones[1:]:
        con_las_dos = relaciones[
            (relaciones["foria"] != analisis.SIN_EMOCIONES)
            & (relaciones["foria_destino"] != analisis.SIN_EMOCIONES)
        ]
        iguales = con_las_dos["foria"] == con_las_dos["foria_destino"]
        relaciones = con_las_dos[iguales if cuales == opciones[2] else ~iguales]
    if relaciones.empty:
        st.caption("No hay vínculos así.")
        return
    tramo = _posts.pagina(len(relaciones), f"{key}_pagina_{cuales}", 10)
    for r in relaciones.iloc[tramo].itertuples(index=False):
        uno, otro = st.columns(2, gap="medium")
        destino = r.quien_destino or "un post que no está"
        verbo = _VERBO.get(r.tipo, f"({r.tipo})")
        with uno:
            _posts.mostrar(
                [
                    _posts.ficha(
                        r.quien,
                        r.fecha,
                        html.escape(r.texto) or "<i>Reposteo sin texto propio.</i>",
                        foria=_foria(r.foria),
                        datos=(f"{verbo} {destino}",),
                    )
                ]
            )
        with otro:
            if r.estado == analisis.FALTA:
                st.caption("El otro post no se capturó.")
                continue
            aviso = {
                analisis.EMBEBIDO: "Copia que traía la cita: ese post no se analizó.",
                analisis.SIN_ANALIZAR: "Este corpus todavía no se analizó.",
            }.get(r.estado, "")
            _posts.mostrar(
                [
                    _posts.ficha(
                        r.quien_destino,
                        r.fecha_destino,
                        html.escape(r.texto_destino),
                        foria=_foria(r.foria_destino),
                        nota=aviso,
                    )
                ]
            )


def _foria(valor: str) -> str | None:
    return None if valor == analisis.SIN_EMOCIONES else valor
