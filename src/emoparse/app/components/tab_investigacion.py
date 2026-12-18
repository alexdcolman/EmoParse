"""Vistas de investigación: relaciones, referentes, cuentas, temas y cobertura.

Cada función es una vista independiente del tablero.

Sólo lecturas; comparte todas las métricas con el exportador nativo.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from emoparse.analysis.investigacion import (
    agregados,
    analizar,
    cuentas_por_semana,
    parsear_temas,
)
from emoparse.app.components import _emofilter


def _csv_button(df: pd.DataFrame, filename: str, key: str) -> None:
    st.download_button(
        "Exportar tabla filtrada (CSV)",
        df.to_csv(index=False).encode("utf-8-sig"),
        file_name=filename,
        mime="text/csv",
        key=key,
    )


def _frame(rows: list[dict[str, object]]) -> pd.DataFrame:
    return pd.DataFrame.from_records(rows)


def _choices(df: pd.DataFrame, name: str) -> list[str]:
    if name not in df:
        return []
    return sorted({str(x) for x in df[name].dropna().unique() if str(x).strip()})


def _matrices(db_path: Path, temas: list[str] | None = None) -> Any:
    """Matrices de la corrida y temas pedidos, o `None` si no se pueden calcular."""
    try:
        topics = parsear_temas(temas or [])
        try:
            return analizar(db_path, temas=topics), topics
        except ValueError as exc:
            if "--genero" not in str(exc):
                raise
            st.info("Corrida anterior sin género declarado: elegí la unidad de análisis.")
            genre = st.selectbox(
                "Género",
                ("discurso_presidencial", "articulo_periodistico", "tuit"),
                key="inv_genre_legacy",
            )
            return analizar(db_path, genero=genre, temas=topics), topics
    except (ValueError, OSError) as exc:
        st.error(f"No se pudo analizar la corrida: {exc}")
        return None


def _relaciones(db_path: Path, matrices: Any, key: str) -> list[dict[str, Any]]:
    """Relaciones de la corrida que cumplen los filtros básicos y técnicos."""
    return _emofilter.filtrar_filas(db_path, matrices["relaciones_emocionales"], key=key)


def _agregados(matrices: Any, topics: Any = None) -> Any:
    return agregados(
        {
            "unidades": matrices["unidades"],
            "relaciones_emocionales": matrices["relaciones_emocionales"],
        },
        topics or {},
    )


def _filtrar_relaciones(relation: pd.DataFrame) -> pd.DataFrame:
    """Filtros de la tabla de relaciones."""
    pedidos = (
        ("juez_estado", "Estado del juez", "inv_juez"),
        ("emocion_original", "Emoción", "inv_emocion"),
        ("estatuto_realizacion", "Realización", "inv_estatuto"),
        ("autor_cuenta", "Cuenta", "inv_cuenta_rel"),
    )
    pedidos = tuple(p for p in pedidos if _choices(relation, p[0]))
    if not pedidos:
        return relation
    for lugar, (columna, etiqueta, key) in zip(st.columns(len(pedidos)), pedidos, strict=True):
        valor = lugar.selectbox(etiqueta, ["Todos"] + _choices(relation, columna), key=key)
        if valor != "Todos":
            relation = relation[relation[columna] == valor]
    return relation


def render_relaciones(db_path: Path) -> None:
    """Una fila por emoción: quién, qué, con qué fuente y en qué texto."""
    if (cargado := _matrices(db_path)) is None:
        return
    relation = _filtrar_relaciones(_frame(_relaciones(db_path, cargado[0], "inv_f_rel")))
    st.caption("La fuente no se interpreta automáticamente como objeto de posicionamiento.")
    if relation.empty:
        st.info("Sin relaciones para los filtros seleccionados.")
    else:
        columns = [
            "codigo",
            "unidad_idx",
            "emocion_original",
            "emocion_canonica",
            "experienciador",
            "fuente",
            "tipo_atribucion",
            "estatuto_realizacion",
            "modo_existencia_historico",
            "hipotetica",
            "temporalidad",
            "foria",
            "juez_estado",
            "fragmento",
        ]
        st.dataframe(relation[columns], width="stretch", hide_index=True)
        _csv_button(relation, "relaciones_investigacion.csv", "inv_rel_csv")


def render_referentes(db_path: Path) -> None:
    """Cuántas veces cada referente siente y cuántas es fuente."""
    if (cargado := _matrices(db_path)) is None:
        return
    matrices = cargado[0]
    matrices = {**matrices, "relaciones_emocionales": _relaciones(db_path, matrices, "inv_f_ref")}
    st.caption(
        "Agrupamiento por etiqueta almacenada; cuando falta un referente canónico, "
        "las denominaciones literales NO se unifican automáticamente."
    )
    refs = _frame(_agregados(matrices)["referentes_roles"])
    if refs.empty:
        st.info("No hay referentes registrados.")
    else:
        role = st.selectbox("Rol", ["Todos"] + _choices(refs, "rol"), key="inv_ref_role")
        if role != "Todos":
            refs = refs[refs["rol"] == role]
        st.dataframe(refs, width="stretch", hide_index=True)
        _csv_button(refs, "referentes_investigacion.csv", "inv_ref_csv")


def render_cuentas(db_path: Path) -> None:
    """Emociones construidas por cada cuenta, semana a semana."""
    if (cargado := _matrices(db_path)) is None:
        return
    matrices = cargado[0]
    unit = _frame(matrices["unidades"])
    selected_account = st.selectbox(
        "Cuenta", ["Todas"] + _choices(unit, "autor_cuenta"), key="inv_cuenta"
    )
    accounts = _frame(
        cuentas_por_semana(
            matrices["documentos"],
            matrices["unidades"],
            _relaciones(db_path, matrices, "inv_f_cta"),
        )
    )
    if accounts.empty:
        st.info("Esta corrida no contiene cuentas de publicaciones comparables.")
    else:
        if selected_account != "Todas":
            accounts = accounts[accounts["autor_cuenta"] == selected_account]
        st.caption(
            "Serie completa por cuenta y semana; los recortes por cuenta no cambian los denominadores de las demás."
        )
        st.dataframe(accounts, width="stretch", hide_index=True)
        if selected_account != "Todas" and accounts["periodo_iso_semana"].astype(bool).any():
            series = accounts.pivot_table(
                index="periodo_iso_semana",
                columns="autor_cuenta",
                values="n_emociones",
                aggfunc="sum",
                fill_value=0,
            )
            st.line_chart(series, width="stretch")
        if selected_account == "Todas":
            st.caption("Seleccioná una cuenta para ver su trayectoria temporal.")
        _csv_button(accounts, "cuentas_semanas.csv", "inv_cuenta_csv")
        st.caption(
            "Sin actividad en una semana no implica ausencia de emoción. "
            "Un perfil discursivo de cuenta requiere observaciones longitudinales suficientes."
        )
    profiles = _frame(matrices["perfiles_publicos"])
    if not profiles.empty:
        st.markdown("##### Metadatos públicos de las cuentas")
        st.caption(
            "Datos de perfil observados al importar el corpus. No representan "
            "series históricas, preferencias políticas ni estados emocionales."
        )
        if selected_account != "Todas":
            profiles = profiles[profiles["handle"] == selected_account]
        st.dataframe(profiles, width="stretch", hide_index=True)
        _csv_button(profiles, "perfiles_publicos.csv", "inv_perfiles_csv")


def render_temas(db_path: Path) -> None:
    """Temas definidos por expresiones textuales y sus cruces."""
    text = st.text_area(
        "Un tema por línea: nombre=expresión,expresión",
        value="",
        placeholder="educación=escuela,universidad\neconomía=inflación,salario",
        key="inv_temas",
    )
    st.caption(
        "Coincidencias de palabras o frases definidas por vos, sin inferir "
        "posicionamientos ni temas implícitos. Un texto puede recibir varios temas."
    )
    cargado = _matrices(db_path, [line.strip() for line in text.splitlines() if line.strip()])
    if cargado is None:
        return
    matrices, topics = cargado
    if topics:
        relaciones = _relaciones(db_path, matrices, "inv_f_tem")
        matrices = {**matrices, "relaciones_emocionales": relaciones}
    scoped = _agregados(matrices, topics)
    topics_df = _frame(scoped["temas"])
    if topics_df.empty:
        st.info("Definí uno o más temas arriba para ver los cruces.")
    else:
        st.dataframe(topics_df, width="stretch", hide_index=True)
        assignments = _frame(scoped["asignaciones_temas"])
        st.caption("Fragmentos concretos que fundamentan la asignación temática:")
        st.dataframe(assignments, width="stretch", hide_index=True)
        _csv_button(assignments, "asignaciones_temas.csv", "inv_temas_csv")
        account_topics = _frame(scoped["cuentas_temas_semanas"])
        if not account_topics.empty:
            st.markdown("##### Cuentas × semanas × temas")
            st.dataframe(account_topics, width="stretch", hide_index=True)
            _csv_button(account_topics, "cuentas_temas_semanas.csv", "inv_cuenta_tema_csv")
        st.caption(
            "Un texto puede estar en varios temas: no sumar columnas temáticas como si fueran casos únicos."
        )


def render_cobertura(db_path: Path) -> None:
    """Cuántas unidades tienen detecciones y qué objetó el juez."""
    if (cargado := _matrices(db_path)) is None:
        return
    matrices = cargado[0]
    unit = _frame(matrices["unidades"])
    relation = _frame(matrices["relaciones_emocionales"])
    if unit.empty:
        st.info("No hay unidades para esta selección.")
    else:
        st.metric("Unidades seleccionadas", len(unit))
        st.metric("Unidades con detecciones", int((unit["n_emociones"] > 0).sum()))
    st.metric("Relaciones según filtros", len(relation))
    if not relation.empty:
        review_counts = relation.groupby("juez_estado", dropna=False).size().reset_index(name="n")
        st.dataframe(review_counts, width="stretch", hide_index=True)
        st.caption(
            "Las alertas no son veredictos humanos. Los valores de versiones anteriores se muestran "
            "como fueron guardados."
        )
        _csv_button(relation, "auditoria_relaciones.csv", "inv_quality_csv")
