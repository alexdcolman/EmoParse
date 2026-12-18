"""C12: informe descriptivo de la muestra C10/C11 una vez adjudicada."""

from __future__ import annotations

import pandas as pd
import streamlit as st

from emoparse.analysis.auditoria_adjudicada_c12 import (
    DETALLE,
    RESUMEN,
    auditar_adjudicaciones,
)


def _csv(data: list[dict[str, object]], columns: tuple[str, ...]) -> bytes:
    return pd.DataFrame(data, columns=columns).to_csv(index=False).encode("utf-8-sig")


def render(
    muestra: list[dict[str, object]],
    revision_a: list[dict[str, str]],
    revision_b: list[dict[str, str]],
    adjudicaciones: list[dict[str, str]],
) -> None:
    with st.expander("Auditoría de adjudicaciones y detecciones", expanded=False):
        st.caption(
            "Comparación de las detecciones originales con las decisiones humanas adjudicadas. "
            "La muestra está estratificada y la revisión estuvo informada por las inferencias. "
            "Las proporciones son descriptivas de las unidades adjudicadas y evaluables. "
            "La coincidencia de configuraciones se calcula por igualdad literal de las tuplas."
        )
        try:
            results = auditar_adjudicaciones(muestra, revision_a, revision_b, adjudicaciones)
        except (ValueError, KeyError, TypeError) as exc:
            st.error(f"No se puede generar el informe: {exc}")
            return
        overview = results["resumen"][-1]
        st.caption(
            f"Unidades de la muestra: {overview['unidades_muestra']}; "
            f"adjudicadas y evaluables: {overview['adjudicadas_si_no']}; "
            f"sin adjudicar: {overview['pendientes_adjudicacion']}; "
            f"sin dos revisiones evaluables: {overview['sin_par_evaluable']}."
        )
        st.dataframe(
            pd.DataFrame(results["resumen"], columns=RESUMEN),
            width="stretch",
            hide_index=True,
        )
        st.download_button(
            "Exportar resumen de la auditoría",
            _csv(results["resumen"], RESUMEN),
            file_name="resumen_c12.csv",
            mime="text/csv",
            key="c12_resumen",
        )
        st.markdown("##### Casos para revisar")
        st.dataframe(
            pd.DataFrame(results["casos_revision"], columns=DETALLE),
            width="stretch",
            hide_index=True,
        )
        st.download_button(
            "Exportar casos",
            _csv(results["casos_revision"], DETALLE),
            file_name="casos_revision_c12.csv",
            mime="text/csv",
            key="c12_casos",
        )
        st.download_button(
            "Exportar todas las unidades",
            _csv(results["detalle"], DETALLE),
            file_name="detalle_c12.csv",
            mime="text/csv",
            key="c12_detalle",
        )
