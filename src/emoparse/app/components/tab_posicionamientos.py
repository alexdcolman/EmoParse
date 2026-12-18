"""Revisión de propuestas C7 desde carpetas externas; sin escrituras sobre SQLite."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pandas as pd
import streamlit as st

from emoparse.analysis.posicionamientos import (
    CAMPOS,
    CAMPOS_REVISION,
    CAMPOS_SERIES,
    CAMPOS_SERIES_VOCES,
    VERSION_CONTRATO,
    _series,
    _series_voces,
    validar_revisiones,
)


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def _csv_bytes(df: pd.DataFrame) -> bytes:
    return df.to_csv(index=False).encode("utf-8-sig")


def render() -> None:
    with st.container():
        st.caption(
            "Permite consultar y revisar propuestas de orientación respecto de objetos "
            "de investigación definidos explícitamente. Las propuestas se producen mediante "
            "una ejecución local optativa y se conservan fuera de la SQLite original. "
            "La orientación, la voz y su evidencia requieren revisión humana."
        )
        directory = st.text_input(
            "Carpeta de resultados (con manifest.json)",
            value="",
            key="inv_c7_directorio",
        ).strip()
        if not directory:
            st.info(
                "Indicá la carpeta creada mediante el comando de posicionamientos para consultar los resultados."
            )
            return
        folder = Path(directory).expanduser()
        try:
            manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
            if manifest.get("contrato") != VERSION_CONTRATO:
                raise ValueError("Versión C7 incompatible")
            positions = _read_csv(folder / "posiciones.csv")
            unit_rows = _read_csv(folder / "unidades_evaluadas.csv")
            reviews = _read_csv(folder / "revisiones.csv")
            if positions and set(CAMPOS) - set(positions[0]):
                raise ValueError("Columnas de posiciones incompletas")
            if not (folder / "series.csv").is_file():
                raise ValueError("Falta la serie C7")
            if len({r["clave"] for r in reviews}) != len(reviews):
                raise ValueError("Claves de revisión duplicadas")
        except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError) as exc:
            st.error(f"No se pudo leer el resultado: {exc}")
            return
        st.caption(
            f"{manifest['unidades_evaluadas']} combinaciones unidad × objeto examinadas; "
            f"{manifest['propuestas']} propuestas; {manifest['errores']} incidencias. "
            f"Estado: {manifest['estado']}."
        )
        st.markdown("##### Propuestas y evidencia")
        if positions:
            frame = pd.DataFrame(positions)
            view = [
                "objeto",
                "cuenta",
                "semana",
                "texto",
                "orientacion",
                "voz",
                "tipo_voz",
                "evidencia",
                "marca_voz",
                "justificacion",
                "revision_estado",
            ]
            st.dataframe(frame[view], width="stretch", hide_index=True)
            st.download_button(
                "Exportar propuestas",
                _csv_bytes(frame),
                "posiciones.csv",
                mime="text/csv",
                key="inv_c7_posiciones_csv",
            )
        else:
            st.info("El modelo no propuso posicionamientos en las unidades examinadas.")
        st.markdown("##### Revisión humana")
        st.caption(
            "Por cada propuesta se puede aprobar, rechazar o modificar la orientación y "
            "la voz representada. Las modificaciones requieren ambos campos. "
            "Descargar el CSV y utilizarlo al consolidar los resultados."
        )
        if positions:
            initial = pd.DataFrame(reviews, columns=list(CAMPOS_REVISION))
            edited = st.data_editor(
                initial,
                width="stretch",
                hide_index=True,
                disabled=["clave"],
                num_rows="fixed",
                key="inv_c7_revisiones_editor",
                column_config={
                    "decision": st.column_config.SelectboxColumn(
                        "Decisión",
                        options=["pendiente", "aprobar", "rechazar", "modificar"],
                        required=True,
                    ),
                    "orientacion_revisada": st.column_config.SelectboxColumn(
                        "Orientación revisada",
                        options=["", "favorable", "desfavorable", "ambivalente", "indeterminada"],
                    ),
                },
            )
            try:
                revised = validar_revisiones(positions, edited.fillna("").to_dict(orient="records"))
            except ValueError as exc:
                st.error(f"Revisión inconsistente: {exc}")
            else:
                st.download_button(
                    "Exportar revisiones",
                    _csv_bytes(edited.fillna("")),
                    "revisiones_c7.csv",
                    mime="text/csv",
                    key="inv_c7_revisiones_csv",
                )
                st.markdown("##### Series según revisiones de esta sesión")
                series = pd.DataFrame(_series(unit_rows, revised), columns=list(CAMPOS_SERIES))
                st.dataframe(series, width="stretch", hide_index=True)
                st.download_button(
                    "Exportar series revisadas",
                    _csv_bytes(series),
                    "series_revisadas_c7.csv",
                    mime="text/csv",
                    key="inv_c7_series_csv",
                )
                st.markdown("##### Posiciones por voz representada")
                voices = pd.DataFrame(_series_voces(revised), columns=list(CAMPOS_SERIES_VOCES))
                st.dataframe(voices, width="stretch", hide_index=True)
                st.download_button(
                    "Exportar posiciones por voz",
                    _csv_bytes(voices),
                    "series_voces_c7.csv",
                    mime="text/csv",
                    key="inv_c7_voces_csv",
                )
        else:
            series = pd.DataFrame(_series(unit_rows, []), columns=list(CAMPOS_SERIES))
            st.dataframe(series, width="stretch", hide_index=True)
