"""C11: comparación de dos planillas C10 en Investigación, sin escribir en SQLite."""

from __future__ import annotations

import csv
import io

import pandas as pd
import streamlit as st

from emoparse.analysis.acuerdo_revision_c11 import (
    ADJUDICACIONES,
    COTEJO,
    RESUMEN,
    comparar_revisiones,
    plantilla_adjudicacion,
)


def _cargar(archivo: object) -> list[dict[str, str]]:
    return list(csv.DictReader(io.StringIO(archivo.getvalue().decode("utf-8-sig"))))  # type: ignore[attr-defined]


def _csv(rows: list[dict[str, object]], cols: tuple[str, ...]) -> bytes:
    return pd.DataFrame(rows, columns=cols).to_csv(index=False).encode("utf-8-sig")


def render(muestra: list[dict[str, object]]) -> None:
    with st.expander("Comparar dos revisiones humanas", expanded=False):
        st.caption(
            "Se utilizan las unidades de la muestra visible arriba. Cada persona carga su "
            "planilla por separado. Las revisiones están informadas por las propuestas del "
            "modelo; esta comparación no mide validez semántica ni reemplaza el golden v2."
        )
        cols = st.columns(2)
        one = cols[0].file_uploader("Revisión A (CSV)", type=["csv"], key="c11_a")
        two = cols[1].file_uploader("Revisión B (CSV)", type=["csv"], key="c11_b")
        final = st.file_uploader(
            "Adjudicaciones (CSV, opcional)", type=["csv"], key="c11_adjudicacion"
        )
        st.download_button(
            "Descargar plantilla de adjudicación",
            _csv(plantilla_adjudicacion(muestra), ADJUDICACIONES),
            file_name="adjudicaciones_c11.csv",
            mime="text/csv",
            key="c11_template",
        )
        if one is None or two is None:
            st.info("Cargar las dos revisiones para comparar.")
            return
        try:
            review_a, review_b = _cargar(one), _cargar(two)
            adjudications = _cargar(final) if final is not None else None
            results = comparar_revisiones(muestra, review_a, review_b, adjudications)
        except (ValueError, TypeError, KeyError, UnicodeDecodeError, AttributeError) as exc:
            st.error(f"No se pueden cotejar las revisiones: {exc}")
            return
        st.dataframe(
            pd.DataFrame(results["resumen"], columns=RESUMEN),
            width="stretch",
            hide_index=True,
        )
        disagree = [
            r
            for r in results["comparacion"]
            if r["estado_acuerdo"] in {"discrepa_presencia", "difiere_configuracion_literal"}
        ]
        st.caption(
            f"Unidades cotejadas: {len(results['comparacion'])}; discrepancias explícitas: "
            f"{len(disagree)}. La tasa de acuerdo usa únicamente pares evaluables."
        )
        st.dataframe(pd.DataFrame(disagree, columns=COTEJO), width="stretch", hide_index=True)
        st.download_button(
            "Exportar comparación",
            _csv(results["comparacion"], COTEJO),
            "comparacion_c11.csv",
            mime="text/csv",
            key="c11_comparacion",
        )
        st.download_button(
            "Exportar desacuerdos",
            _csv(disagree, COTEJO),
            "desacuerdos_c11.csv",
            mime="text/csv",
            key="c11_desacuerdos",
        )
        st.download_button(
            "Exportar resumen",
            _csv(results["resumen"], RESUMEN),
            "resumen_c11.csv",
            mime="text/csv",
            key="c11_resumen",
        )

    if adjudications is not None:
        from emoparse.app.components.tab_auditoria_adjudicada_c12 import render as render_c12

        render_c12(muestra, review_a, review_b, adjudications)
