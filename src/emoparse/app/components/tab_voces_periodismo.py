"""Interfaz C9 para localizar citas y revisar responsables en artículos periodísticos."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from emoparse.analysis.voces_periodismo import analizar_voces, aplicar_revisiones


def _csv(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode("utf-8-sig")


def render(db: Path) -> None:
    with st.container():
        st.caption(
            "Ubicación literal de citas y marcas emocionales. El experienciador de una emoción "
            "y la autoría declarada de la nota no identifican por sí solos al responsable "
            "del enunciado. Las voces se incorporan a los resultados únicamente mediante revisión."
        )
        try:
            tables = analizar_voces(db)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            st.info(f"Esta vista requiere una corrida de artículos periodísticos: {exc}")
            return
        st.markdown("##### Cobertura y fuentes")
        st.dataframe(pd.DataFrame(tables["cobertura"]), width="stretch", hide_index=True)
        st.dataframe(pd.DataFrame(tables["documentos"]), width="stretch", hide_index=True)
        quotes = pd.DataFrame(tables["citas"])
        st.markdown("##### Fragmentos citados localizados")
        if quotes.empty:
            st.caption("No se localizaron fragmentos entre comillas completas.")
        else:
            st.dataframe(quotes, width="stretch", hide_index=True)
            st.download_button(
                "Exportar citas", _csv(quotes), "citas_c9.csv", mime="text/csv", key="inv_c9_citas"
            )
        attrib = pd.DataFrame(tables["atribuciones"])
        st.markdown("##### Emociones, marcas y zonas de cita")
        if attrib.empty:
            st.info("No hay anotaciones emocionales en las unidades analizadas.")
            return
        view = [
            "codigo",
            "unidad_idx",
            "emocion",
            "experienciador",
            "marca_experienciador",
            "tipo_atribucion_emocional",
            "zona_marca",
            "autor_declarado",
            "enunciador_anotado",
            "texto_unidad",
        ]
        st.dataframe(attrib[view], width="stretch", hide_index=True)
        st.download_button(
            "Exportar relaciones",
            _csv(attrib),
            "atribuciones_c9.csv",
            mime="text/csv",
            key="inv_c9_atribuciones",
        )
        st.markdown("##### Revisión humana de la voz representada")
        st.caption(
            "Una fila por emoción. Para validar: indicar clase, responsable (salvo indeterminada) "
            "y evidencia literal presente en el texto. Una cita directa exige evidencia entre comillas. "
            "La revisión se descarga a CSV y se conserva fuera de la SQLite."
        )
        initial = pd.DataFrame(tables["revisiones"])
        edited = st.data_editor(
            initial,
            width="stretch",
            hide_index=True,
            num_rows="fixed",
            disabled=["clave", "huella_unidad"],
            key="inv_c9_editor",
            column_config={
                "decision": st.column_config.SelectboxColumn(
                    "Decisión",
                    options=["pendiente", "validar", "rechazar"],
                    required=True,
                ),
                "voz_clase": st.column_config.SelectboxColumn(
                    "Clase de voz",
                    options=["", "redaccion", "cita_directa", "discurso_referido", "indeterminada"],
                ),
            },
        )
        review_rows = edited.fillna("").to_dict(orient="records")
        try:
            verified = aplicar_revisiones(tables["atribuciones"], review_rows)
        except ValueError as exc:
            st.error(f"Revisión incompleta o inconsistente: {exc}")
            return
        st.download_button(
            "Exportar revisiones",
            _csv(edited.fillna("")),
            "revisiones_c9.csv",
            mime="text/csv",
            key="inv_c9_revisiones",
        )
        approved = pd.DataFrame([r for r in verified if r["revision_estado"] == "validada"])
        st.markdown("##### Atribuciones de voz validadas en esta sesión")
        if approved.empty:
            st.caption("Todavía no hay atribuciones de voz validadas.")
        else:
            st.dataframe(approved, width="stretch", hide_index=True)
            st.download_button(
                "Exportar voces validadas",
                _csv(approved),
                "voces_validadas_c9.csv",
                mime="text/csv",
                key="inv_c9_validadas",
            )
