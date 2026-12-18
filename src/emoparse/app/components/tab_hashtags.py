"""Hashtags: cuánto se usa cada uno, con qué función y en qué entorno emocional."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from emoparse.analysis import marcas as analisis
from emoparse.app import data
from emoparse.app.components import _posts
from emoparse.app.components._emofilter import filtro_plegado
from emoparse.app.etiquetas import HASHTAG, nombre
from emoparse.viz import network_charts

_VISIBLES = 20


def render(db_path: Path) -> None:
    """Los más usados, qué función cumplen y cada uso en su post."""
    marcas = data.get_marcas(db_path)
    usos = marcas[marcas["tipo"] == "hashtag"]
    if usos.empty:
        st.info("Estos textos no tienen hashtags.")
        return
    emociones, filtradas = filtro_plegado(
        db_path, key="hash", ayuda="Deja los usos en posts con alguna de esas emociones."
    )
    if filtradas:
        usos = usos[usos["codigo"].isin(set(emociones["codigo"]))]
        if usos.empty:
            st.info("Ningún post con hashtags cumple los filtros.")
            return
    resumen = analisis.valores(usos)
    st.caption(f"Hashtags distintos: {len(resumen)}. Usos: {len(usos)}.")

    st.markdown("### Los más usados")
    mayores = resumen["visible"].head(_VISIBLES)
    cuentas = (
        usos[usos["visible"].isin(mayores)]
        .assign(foria=lambda t: t["foria"].fillna(""))
        .groupby(["visible", "foria"], as_index=False)
        .size()
        .rename(columns={"size": "n"})
    )
    orden = {v: i for i, v in enumerate(mayores)}
    cuentas = cuentas.sort_values("visible", key=lambda s: s.map(orden), kind="stable")
    st.plotly_chart(
        network_charts.composicion(cuentas, "visible", "usos"),
        width="stretch",
        config={"displaylogo": False},
    )
    if usos["foria"].isna().all():
        st.info("Falta analizar los usos: se hace con la etapa `hashtag_semiotics`.")
    else:
        st.caption("El color es la foria del post en cada uso, según la etapa `hashtag_semiotics`.")
        _funciones(usos, resumen)
    _leer(usos, resumen)


def _funciones(usos: pd.DataFrame, resumen: pd.DataFrame) -> None:
    st.markdown("### Para qué se usan")
    _posts.definiciones(HASHTAG, usos["uso"].dropna().value_counts().to_dict())
    tabla = pd.DataFrame(
        {
            "Hashtag": resumen["visible"],
            "Usos": resumen["apariciones"],
            "Función dominante": [nombre(HASHTAG, u) for u in resumen["uso"]],
            "Todas sus funciones": [
                ", ".join(f"{nombre(HASHTAG, f)} ({n})" for f, n in u.items())
                for u in resumen["usos"]
            ],
        }
    )
    st.dataframe(
        tabla, width="stretch", hide_index=True, height=min(36 * (len(tabla) + 1) + 2, 400)
    )
    st.caption(
        "Una función domina si reúne al menos la mitad de los usos; si ninguna llega, es mixto: "
        f"{HASHTAG['mixto'].ejemplo.lower()}"
    )
    _posts.exportar(tabla, "hashtags.csv", "hash_exportar")


def _leer(usos: pd.DataFrame, resumen: pd.DataFrame) -> None:
    st.markdown("### Leer los usos")
    cantidad = dict(zip(resumen["visible"], resumen["apariciones"], strict=True))
    izquierda, derecha = st.columns(2)
    elegido = izquierda.selectbox(
        "Hashtag", list(cantidad), format_func=lambda h: f"{h} ({cantidad[h]})", key="hash_cual"
    )
    propios = usos[usos["visible"] == elegido]
    funciones = list(propios["uso"].dropna().value_counts().index)
    if len(funciones) > 1:
        cuales = derecha.multiselect(
            "Función",
            funciones,
            format_func=lambda f: nombre(HASHTAG, f),
            placeholder="Todas",
            key=f"hash_funcion_{elegido}",
        )
        if cuales:
            propios = propios[propios["uso"].isin(cuales)]
    _posts.apariciones(propios, f"hash_pagina_{elegido}", HASHTAG)
