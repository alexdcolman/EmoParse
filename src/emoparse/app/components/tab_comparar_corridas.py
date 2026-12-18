"""Comparación C6 sobre múltiples SQLite de investigación, de solo lectura."""

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from emoparse.analysis.comparar_corridas import comparar, parsear_corrida


def render(db_path: Path) -> None:
    with st.container():
        st.caption(
            "Indicá dos o más SQLite, una por línea. Cada nombre identifica una corrida. "
            "Las tablas conservan el género, las unidades y los denominadores. "
            "Se comparan inferencias por unidad únicamente cuando coinciden el "
            "identificador y el texto."
        )
        raw = st.text_area(
            "Corridas (NOMBRE=/ruta/a/run.sqlite)",
            value=f"actual={db_path}",
            height=110,
            key="inv_c6_corridas",
        )
        raw_topics = st.text_area(
            "Temas comunes opcionales (nombre=palabra,expresión)",
            value="",
            height=75,
            key="inv_c6_temas",
        )
        if not st.button("Comparar corridas", key="inv_c6_ejecutar"):
            return
        try:
            from emoparse.analysis.investigacion import parsear_temas

            runs = [parsear_corrida(line.strip()) for line in raw.splitlines() if line.strip()]
            topics = parsear_temas([x.strip() for x in raw_topics.splitlines() if x.strip()])
            result = comparar(runs, topics)
        except (ValueError, OSError) as exc:
            st.error(str(exc))
            return
        for filename, title in (
            ("corridas", "Resumen por corrida"),
            ("cuentas_periodos", "Cuentas y períodos observados"),
            ("cuentas_temas_periodos", "Cuentas, períodos y temas"),
            ("emociones_periodos", "Emociones construidas por período"),
            ("pares_corridas", "Solapamientos y comparabilidad"),
            ("cotejo_unidades", "Cotejo de unidades con texto idéntico"),
        ):
            st.markdown(f"##### {title}")
            table = pd.DataFrame(result[filename])
            if table.empty:
                st.caption("Sin filas para este conjunto de corridas.")
            else:
                st.dataframe(table, width="stretch", hide_index=True)
                st.download_button(
                    "Exportar CSV",
                    table.to_csv(index=False).encode("utf-8-sig"),
                    file_name=f"{filename}.csv",
                    mime="text/csv",
                    key=f"inv_c6_{filename}",
                )
        st.caption(
            "Los intervalos sin publicaciones analizadas quedan fuera de las series. "
            "La comparación no equivale a validación contra anotaciones humanas."
        )
