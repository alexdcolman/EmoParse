"""Revisión asistida exploratoria, independiente del golden de anotación ciega."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from emoparse.analysis.revision_transversal import (
    REVISIONES,
    cotejar_revision,
    plantilla_revision,
    preparar_muestra,
)


def _csv(frame: pd.DataFrame) -> bytes:
    return frame.to_csv(index=False).encode("utf-8-sig")


def render(db_path: Path) -> None:
    with st.container():
        st.caption(
            "Selección reproducible de unidades, incluidas las que no tienen emociones detectadas. "
            "Esta revisión muestra las predicciones del modelo: sirve para auditar las salidas "
            "exploratorias y no equivale a la anotación ciega del golden v2."
        )
        genre = st.selectbox(
            "Género del corpus",
            ["tuit", "discurso_presidencial", "articulo_periodistico"],
            key="c10_genero",
        )
        quota = st.number_input("Máximo de unidades por género", 1, 100000, 30, key="c10_cuota")
        seed = st.number_input("Semilla reproducible", 0, 1000000, 17, key="c10_semilla")
        label = st.text_input("Etiqueta de la corrida", value=db_path.stem, key="c10_etiqueta")
        try:
            sample = preparar_muestra(
                [(label, db_path, genre)], cuota=int(quota), semilla=int(seed)
            )
        except (OSError, ValueError, KeyError, TypeError) as exc:
            st.info(f"No se puede preparar la muestra con estos parámetros: {exc}")
            return
        st.caption(
            f"Unidades seleccionadas: {len(sample)}; incluye casos con detecciones y sin ellas."
        )
        st.dataframe(pd.DataFrame(sample), width="stretch", hide_index=True)
        st.download_button(
            "Exportar muestra",
            _csv(pd.DataFrame(sample)),
            "muestra_c10.csv",
            mime="text/csv",
            key="c10_muestra",
        )
        current = plantilla_revision(sample)
        uploaded = st.file_uploader(
            "Cargar una revisión anterior (CSV)", type=["csv"], key="c10_import"
        )
        if uploaded is not None:
            try:
                import csv
                import io

                current = list(csv.DictReader(io.StringIO(uploaded.getvalue().decode("utf-8-sig"))))
                cotejar_revision(sample, current)
            except (ValueError, OSError, TypeError) as exc:
                st.error(f"La revisión cargada no corresponde a esta muestra: {exc}")
                return
        st.markdown("##### Revisar detección de emociones por unidad")
        st.caption(
            "Marcar si/no sobre presencia de emoción; si se marca 'si', agregar un JSON con una "
            "lista de emociones, cada una con tipo, experienciador y fuente. "
            "Completar anotador y fecha (AAAA-MM-DD) en las decisiones resueltas."
        )
        frame = pd.DataFrame(current, columns=REVISIONES)
        edited = st.data_editor(
            frame,
            width="stretch",
            hide_index=True,
            num_rows="fixed",
            disabled=["clave", "huella_unidad"],
            key="c10_editor",
            column_config={
                "hay_emocion_humana": st.column_config.SelectboxColumn(
                    "Presencia según revisión",
                    options=["pendiente", "si", "no", "no_evaluable"],
                    required=True,
                ),
            },
        )
        records = edited.fillna("").to_dict(orient="records")
        try:
            compared = cotejar_revision(sample, records)
        except ValueError as exc:
            st.error(f"Completar o corregir la revisión antes de exportarla: {exc}")
            return
        st.download_button(
            "Exportar revisiones",
            _csv(edited.fillna("")),
            "revisiones_c10.csv",
            mime="text/csv",
            key="c10_revisiones",
        )
        st.markdown("##### Coincidencias y discrepancias en presencia")
        st.dataframe(pd.DataFrame(compared["resumen"]), width="stretch", hide_index=True)
        st.caption(
            "Los conteos se refieren solo a unidades revisadas. La selección es estratificada "
            "y la revisión está informada por la salida del modelo; no estiman precisión del corpus."
        )

    from emoparse.app.components.tab_acuerdo_revision_c11 import render as render_acuerdo_revision

    render_acuerdo_revision(sample)
