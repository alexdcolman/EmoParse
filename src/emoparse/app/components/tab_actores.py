# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.components.tab_actores
#
#  Vistas por actor: matriz de actores por emociones y foria por intensidad.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

from pathlib import Path

import pandas as pd
import streamlit as st

from emoparse.app import data as data_layer
from emoparse.app.components import _emofilter
from emoparse.viz import charts


def _cargar(db_path: Path, key: str) -> tuple[pd.DataFrame, str] | None:
    """Emociones y columna de actor elegida, o `None` si no hay qué mostrar."""
    df_em = data_layer.get_emociones_filtrables(db_path)
    if df_em.empty:
        st.info("No hay emociones en estos textos.")
        return None
    usar_llm = st.toggle(
        "Ver los nombres tal como los dio el modelo",
        value=False,
        key=f"{key}_usar_llm",
        help="Muestra el experienciador sin unificar en lugar del revisado en Referentes.",
    )
    return df_em, "experienciador" if usar_llm else "experienciador_efectivo"


def render(db_path: Path) -> None:
    """Matriz de actores por emociones y resumen de los más frecuentes."""
    cargado = _cargar(db_path, "act")
    if cargado is None:
        return
    df_em, actor_col = cargado
    df_heat = _emofilter.filter_panel(df_em, key="heat_filter")

    col_a, col_b, col_c = st.columns([1, 1, 1])
    with col_a:
        top_act = st.slider("Cuántos actores", 3, 20, 10, key="heat_top_act")
    with col_b:
        top_emo = st.slider("Cuántas emociones", 3, 15, 8, key="heat_top_emo")
    with col_c:
        normalize = st.toggle("Ver como proporción de cada actor", value=True, key="heat_norm")

    fig_heat = charts.heatmap_actor_emocion(
        df_heat,
        top_actores=top_act,
        top_emociones=top_emo,
        normalize=normalize,
        actor_col=actor_col,
    )
    st.plotly_chart(fig_heat, width="stretch")
    _render_resumen_actores(df_heat, top_act=top_act, actor_col=actor_col)


def render_foria(db_path: Path) -> None:
    """Dispersión de foria por intensidad, por actor."""
    cargado = _cargar(db_path, "scatter")
    if cargado is None:
        return
    df_em, actor_col = cargado
    if "foria" not in df_em.columns or "intensidad" not in df_em.columns:
        st.info("Hace falta haber corrido la etapa `characterizer`.")
        return
    df_sc = _emofilter.filter_panel(df_em, key="scatter_filter")
    top_act = st.slider("Cuántos actores", 3, 12, 6, key="scatter_top_act")
    fig_scatter = charts.scatter_foria_intensidad(
        df_sc, codigo=None, top_actores=top_act, actor_col=actor_col
    )
    st.plotly_chart(fig_scatter, width="stretch")


def _render_resumen_actores(
    df_em: pd.DataFrame,
    top_act: int,
    actor_col: str = "experienciador_efectivo",
) -> None:
    """Renderiza una tabla resumen con los actores más activos."""
    if "tipo_emocion" not in df_em.columns or actor_col not in df_em.columns:
        return
    df_r = df_em[df_em[actor_col].astype(str).str.strip().replace("—", "") != ""]
    if df_r.empty:
        return
    resumen = (
        df_r.groupby(actor_col)
        .agg(
            n_emociones=("tipo_emocion", "count"),
            emociones_distintas=("tipo_emocion", "nunique"),
            emocion_principal=(
                "tipo_emocion",
                lambda x: x.value_counts().index[0] if len(x) else None,
            ),
        )
        .reset_index()
        .rename(columns={actor_col: "experienciador"})
        .sort_values("n_emociones", ascending=False)
        .head(top_act)
    )
    st.markdown(
        f"<p style='font-size:0.92rem;color:var(--dim);'>Top {top_act} actores</p>",
        unsafe_allow_html=True,
    )
    st.dataframe(resumen, width="stretch", height=280, hide_index=True)
