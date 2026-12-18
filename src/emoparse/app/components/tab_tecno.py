"""Marcas del dispositivo: qué hacen hashtags, menciones, enlaces, emojis y recursos gráficos."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from emoparse.analysis import marcas as analisis
from emoparse.app import data
from emoparse.app.components import _posts
from emoparse.app.components._emofilter import filtro_plegado
from emoparse.app.etiquetas import POR_MARCA, nombre
from emoparse.viz import network_charts

_USO = {
    "hashtag": "Función más frecuente",
    "emoji": "Emoción más frecuente",
}
_ETAPA = {
    "hashtag": "hashtag_semiotics",
    "emoji": "emoji_affect",
    "mencion": "tecno_usage",
    "url": "tecno_usage",
    "tecnografismo": "tecno_usage",
}
_VISIBLES = 12


def render(db_path: Path) -> None:
    """Un resumen de todas y el detalle de la que se elija."""
    marcas = data.get_marcas(db_path)
    if marcas.empty:
        st.info("Estos textos no tienen marcas, o falta correr la etapa `technoparse`.")
        return
    emociones, filtradas = filtro_plegado(
        db_path, key="marcas", ayuda="Deja las marcas de posts con alguna de esas emociones."
    )
    codigos = set(data.get_unidades(db_path)["codigo"])
    if filtradas:
        codigos &= set(emociones["codigo"])
    marcas = marcas[marcas["codigo"].isin(codigos)]
    if marcas.empty:
        st.info("Ningún post con marcas cumple los filtros.")
        return
    resumen = analisis.resumen(marcas, len(codigos))
    _resumen(resumen, len(codigos))
    tipos = list(resumen["tipo"])
    tipo = (
        st.segmented_control(
            "Detalle",
            tipos,
            default=tipos[0],
            format_func=analisis.TIPOS.__getitem__,
            key="marcas_tipo",
            label_visibility="collapsed",
        )
        or tipos[0]
    )
    _detalle(db_path, tipo, marcas[marcas["tipo"] == tipo])


def _resumen(resumen: pd.DataFrame, posts: int) -> None:
    """Una fila por tipo de marca."""

    def uso(fila) -> str:
        if not fila.uso:
            return f"falta la etapa {_ETAPA[fila.tipo]}"
        return f"{nombre(POR_MARCA.get(fila.tipo, {}), fila.uso)} ({fila.uso_parte:.0%})"

    filas = list(resumen.itertuples(index=False))
    st.markdown("### Resumen")
    st.dataframe(
        pd.DataFrame(
            {
                "Marca": [analisis.TIPOS[f.tipo] for f in filas],
                "Posts que la usan": [f.parte * 100 for f in filas],
                "Apariciones": [f.apariciones for f in filas],
                "Distintas": [f.distintas for f in filas],
                "La más usada": [f"{f.principal} ({f.veces})" for f in filas],
                "Para qué, más seguido": [uso(f) for f in filas],
            }
        ),
        width="stretch",
        hide_index=True,
        column_config={
            "Posts que la usan": st.column_config.ProgressColumn(
                format="%.0f%%", min_value=0, max_value=100
            )
        },
    )
    st.caption(
        f"Sobre {posts} posts. El porcentaje de la última columna se calcula sobre las apariciones "
        "con uso resuelto. Un mismo emoji repetido (por ejemplo, tres risas seguidas) cuenta una vez."
    )


def _detalle(db_path: Path, tipo: str, marcas: pd.DataFrame) -> None:
    etiquetas = POR_MARCA.get(tipo, {})
    usos = analisis.por_uso(marcas, data.get_forias(db_path))
    resueltas = int(marcas["uso"].notna().sum())
    st.markdown(f"### {analisis.TIPOS[tipo]}: para qué se usan")
    if usos.empty:
        st.info(f"Falta analizar los usos: se hace con la etapa `{_ETAPA[tipo]}`.")
    else:
        cuentas = usos.groupby("uso", sort=False)["n"].sum()
        st.caption(
            f"Con uso resuelto: {resueltas} de {len(marcas)} apariciones. El color es la foria más "
            "frecuente del post: indica dónde aparece la marca, no qué provoca."
        )
        visibles = usos[usos["uso"].isin(cuentas.index[:_VISIBLES])]
        st.plotly_chart(
            network_charts.composicion(
                visibles.assign(uso=[nombre(etiquetas, u) for u in visibles["uso"]]),
                "uso",
                "apariciones",
            ),
            width="stretch",
            config={"displaylogo": False},
        )
        if len(cuentas) > _VISIBLES:
            st.caption(f"Se ven los {_VISIBLES} más frecuentes, de {len(cuentas)}.")
        if etiquetas:
            _posts.definiciones(etiquetas, {str(u): int(n) for u, n in cuentas.items()})
    valores = analisis.valores(marcas)
    tabla = pd.DataFrame(
        {
            analisis.SINGULAR[tipo]: valores["visible"],
            "Apariciones": valores["apariciones"],
            "Posts": valores["posts"],
            _USO.get(tipo, "Uso más frecuente"): [nombre(etiquetas, u) for u in valores["uso"]],
        }
    )
    st.markdown("### Cuáles")
    st.dataframe(
        tabla, width="stretch", hide_index=True, height=min(36 * (len(tabla) + 1) + 2, 400)
    )
    _posts.exportar(tabla, f"marcas_{tipo}.csv", f"marcas_exportar_{tipo}")
    _leer(tipo, marcas, valores, etiquetas)


def _leer(tipo: str, marcas: pd.DataFrame, valores: pd.DataFrame, etiquetas: dict) -> None:
    """Cada aparición en su post."""
    st.markdown("### Leer los usos")
    cantidad = dict(zip(valores["visible"], valores["apariciones"], strict=True))
    izquierda, derecha = st.columns(2)
    cual = izquierda.selectbox(
        analisis.SINGULAR[tipo],
        ["", *cantidad],
        format_func=lambda v: f"{v} ({cantidad[v]})" if v else "Todas",
        key=f"marcas_cual_{tipo}",
    )
    usos = list(marcas["uso"].dropna().value_counts().index)
    cuales = (
        derecha.multiselect(
            "Uso",
            usos,
            format_func=lambda u: nombre(etiquetas, u),
            placeholder="Todos",
            key=f"marcas_uso_{tipo}",
        )
        if usos
        else []
    )
    if cual:
        marcas = marcas[marcas["visible"] == cual]
    if cuales:
        marcas = marcas[marcas["uso"].isin(cuales)]
    if marcas.empty:
        st.caption("Ninguna aparición cumple las dos cosas.")
        return
    _posts.apariciones(marcas, f"marcas_pagina_{tipo}_{cual}", etiquetas)
