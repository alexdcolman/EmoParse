# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.components.run_selector
#
#  Selector de la corrida activa y ficha con sus datos.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

from pathlib import Path

import streamlit as st

from emoparse.app import data as data_layer
from emoparse.version import __version__


def render(runs_dir: Path) -> Path | None:
    """Muestra la marca y el selector; devuelve la corrida elegida.

    Devuelve `None` si no hay corridas disponibles.
    """
    st.sidebar.markdown(_brand_markup(), unsafe_allow_html=True)
    runs = data_layer.list_runs(runs_dir)
    if not runs:
        return None
    # El selectbox muestra una etiqueta formateada, pero devuelve
    # el objeto `RunInfo` completo mediante `format_func`.
    selected = st.sidebar.selectbox(
        "Corrida",
        options=runs,
        format_func=_format_run_option,
        key="emoparse_run_selector",
    )
    return selected.path


def _brand_markup() -> str:
    """Marca lateral con la versión canónica del paquete."""
    return (
        "<div class='ep-marca'>EmoParse</div>"
        f"<div class='ep-marca-version'>v{__version__} · análisis discursivo</div>"
    )


def _format_run_option(run: data_layer.RunInfo) -> str:
    estado = {
        "failed": " (con fallas)",
        "running": " (en curso)",
        "paused_budget": " (en pausa)",
    }.get(run.status or "", "")
    return f"{run.name}{estado}"


def render_detalle(db_path: Path) -> None:
    """Identidad de la corrida: género, tamaño, fechas y versiones de recursos."""
    try:
        stats = data_layer.get_run_stats(db_path)
    except Exception as e:  # pragma: no cover — defensa contra DB corrupta
        st.error(f"No se pudo leer la corrida: {e}")
        return
    st.markdown("#### Datos de la corrida")
    filas = {
        "Identificador": stats.get("run_id"),
        "Género": data_layer.format_run_genre_label(stats),
        "Textos": stats.get("n_discursos", 0),
        "Unidades": stats.get("n_frases", 0),
        "Emociones": stats.get("n_emociones", 0),
        "Comienzo": stats.get("started_at"),
        "Final": stats.get("finished_at"),
        "Versión de conocimiento": stats.get("knowledge_version"),
        "Versión de prompts": stats.get("prompt_version"),
        "Versión de ontología": stats.get("ontology_version"),
        "Versión de esquemas": stats.get("schema_version"),
    }
    st.table({"": list(filas), "Valor": [str(v) if v else "—" for v in filas.values()]})
    if stats.get("notes"):
        with st.expander("Notas"):
            st.text(stats["notes"])
