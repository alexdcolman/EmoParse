"""Interacciones: respuestas, citas y reposteos, con las emociones de los dos posts."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from emoparse.analysis import relaciones as analisis
from emoparse.analysis.redes_interaccion import analizar_red
from emoparse.app import data
from emoparse.app.components import _posts, _relaciones
from emoparse.app.components._emofilter import filtro_plegado

_TABLAS = (
    ("cobertura", "Cobertura"),
    ("vinculos", "Vínculos por publicación"),
    ("cuentas_enlaces", "Vínculos entre cuentas, por semana"),
    ("cuentas_semanas", "Actividad de cada cuenta, por semana"),
    ("vinculos_posicionamientos", "Posicionamientos sobre objetos definidos"),
)


def render(db_path: Path) -> None:
    """Con qué tono se contesta, quién se vincula con quién y cada par de posts."""
    relaciones = analisis.internas(data.get_posts_con_foria(db_path))
    if relaciones.empty:
        st.info("Ningún post de estos textos responde, cita o repostea a otro.")
        return
    emociones, filtradas = filtro_plegado(
        db_path,
        key="inter",
        ayuda="Deja los vínculos que parten de un post con alguna de esas emociones.",
    )
    if filtradas:
        relaciones = relaciones[relaciones["origen"].isin(set(emociones["codigo"]))]
    relaciones = _relaciones.elegir_tipos(relaciones, "inter")
    if relaciones.empty:
        st.info("Ningún vínculo cumple los filtros.")
        return
    estados = relaciones["estado"].value_counts()
    partes = [
        f"{texto}: {estados[estado]}"
        for estado, texto in (
            (analisis.CAPTURADO, "con el otro post en el corpus"),
            (analisis.EMBEBIDO, "con la copia que trae la cita"),
            (analisis.FALTA, "sin el otro post, que no se capturó"),
        )
        if estado in estados
    ]
    st.caption(f"Vínculos: {len(relaciones)} ({'; '.join(partes)}).")
    _relaciones.mostrar_tonos(relaciones)
    _entre_cuentas(relaciones)
    _relaciones.leer(relaciones, "inter", "vinculos.csv")
    _tablas(db_path)


def _entre_cuentas(relaciones: pd.DataFrame) -> None:
    tabla = analisis.entre_cuentas(relaciones)
    if tabla.empty:
        return
    st.markdown("### Quién se vincula con quién")
    nombres = {"quien": "Cuenta", "quien_destino": "Con", "vinculos": "Vínculos"}
    st.dataframe(
        tabla.rename(columns=nombres | {t: t.capitalize() for t in tabla.columns[3:]}),
        width="stretch",
        hide_index=True,
        height=min(36 * (len(tabla) + 1) + 2, 400),
    )
    st.caption("«Disfóricos» y «Eufóricos» cuentan el tono del post de la primera cuenta.")


def _tablas(db_path: Path) -> None:
    """Tablas por semana y cruce con los posicionamientos sobre objetos definidos."""
    with st.expander("Tablas por semana, para exportar"):
        carpeta = st.text_input(
            "Posicionamientos sobre objetos definidos (carpeta, opcional)", key="inv_c8_c7"
        ).strip()
        revision = st.text_input(
            "Revisión de esos posicionamientos (CSV, opcional)", key="inv_c8_revision"
        ).strip()
        if not st.button("Armar las tablas", key="inv_c8_ejecutar"):
            return
        try:
            tablas = analizar_red(
                db_path,
                c7=Path(carpeta).expanduser() if carpeta else None,
                revision=Path(revision).expanduser() if revision else None,
            )
        except (ValueError, OSError, KeyError, TypeError) as error:
            st.error(f"No se pudieron armar las tablas: {error}")
            return
        for nombre, titulo in _TABLAS:
            tabla = pd.DataFrame(tablas[nombre])
            if tabla.empty:
                continue
            st.markdown(f"##### {titulo}")
            st.dataframe(tabla, width="stretch", hide_index=True)
            _posts.exportar(tabla, f"{nombre}.csv", f"inv_c8_{nombre}")
