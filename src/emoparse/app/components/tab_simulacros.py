# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.components.tab_simulacros
#
#  Reconstrucción de "simulacros de emoción": descripción analítica de cada
#  emoción discursiva con sus funciones actanciales. Permite filtrar por tipo de
#  actante (mediador, verificadores, operador de modificación), por semas de
#  experienciador y de fuente, y por la emoción reconocida.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import html
from pathlib import Path

import pandas as pd
import streamlit as st

from emoparse.app import _knowledge, styles
from emoparse.app import data as data_layer
from emoparse.app._textmatch import matches, normalize, parse_query
from emoparse.app.components import _emofilter

#: Opciones tipadas de actantes, tomadas del esquema como fuente de verdad.
try:
    from typing import get_args

    from emoparse.core import schemas as _sc

    _ACTANTE_OPTS: dict[str, list[str]] = {
        "mediador": list(get_args(_sc.TipoMediador)),
        "verificador_normativo": list(get_args(_sc.TipoVerificadorNormativo)),
        "verificador_observacional": list(get_args(_sc.TipoVerificadorObservacional)),
        "operador_modificacion": list(get_args(_sc.FuncionOpMod)),
    }
except Exception:  # pragma: no cover — fallback defensivo
    _ACTANTE_OPTS = {
        "mediador": [],
        "verificador_normativo": [],
        "verificador_observacional": [],
        "operador_modificacion": [],
    }

_ACTANTE_LABEL = {
    "mediador": "Mediador",
    "verificador_normativo": "Verificador normativo",
    "verificador_observacional": "Verificador observacional",
    "operador_modificacion": "Operador de modificación",
}

#: Token de paleta por rol del simulacro. El valor concreto vive en
#: `app.styles`, de modo que el mismo rol se ve igual acá, en Búsqueda y en
#: Co-ocurrencia sin que las tres tabs repitan el color.
_ROLE_TOKEN = {
    "experienciador": "rol-experienciador",
    "emocion": "rol-emocion",
    "fuente": "rol-fuente",
    "mediador": "rol-mediador",
    "verificador_normativo": "rol-verif-normativo",
    "verificador_observacional": "rol-verif-observacional",
    "operador_modificacion": "rol-opmod",
}


def _color(role: str) -> str:
    """Color del rol (gris si el rol no está tipificado)."""
    token = _ROLE_TOKEN.get(role)
    return styles.var(token) if token else "var(--text-dim)"


def _lbl(text: str, role: str) -> str:
    """Etiqueta coloreada por rol para los selectores."""
    return f"<span style='font-size:0.92rem;font-weight:600;color:{_color(role)};'>{text}</span>"


_PAGE = 20
_CUALQUIERA = "(cualquiera)"


def render(db_path: Path) -> None:
    """Renderiza la tab de simulacros de emoción."""
    st.caption(
        "Cada simulacro es la descripción analítica de una emoción con sus "
        "funciones actanciales. Filtrá por tipo de actante, por semas del "
        "experienciador y de la fuente, y por emoción."
    )

    df = data_layer.get_simulacros(db_path)
    if df.empty:
        st.info(
            "No hay emociones materializadas. Corré `explode_emotions` "
            "(y opcionalmente `actants`/`semas`)."
        )
        return

    # ── Filtros ───────────────────────────────────────────────────────────────
    filas = _emofilter.filtrar_filas(
        db_path, df.to_dict(orient="records"), key="sim_filtro", unidad="frase_idx"
    )
    df = pd.DataFrame(filas, columns=df.columns)
    if df.empty:
        st.info("Ninguna emoción cumple esos filtros.")
        return
    emociones = sorted(e for e in df["tipo_emocion_canonico"].dropna().unique() if str(e).strip())
    semas_vocab = _knowledge.semas_list()

    query = st.text_input(
        "Buscar por texto",
        key="sim_query",
        placeholder='ítem léxico o "sintagma exacto" o "modelo de (la) libertad"',
    )

    c1, c2 = st.columns(2)
    with c1:
        st.markdown(_lbl("Emoción", "emocion"), unsafe_allow_html=True)
        emo_sel = st.multiselect(
            "Emoción", emociones, key="sim_emo", label_visibility="collapsed", placeholder="Elegir"
        )
    with c2:
        st.markdown(
            "<span style='font-size:0.92rem;color:var(--text-dim);'>Semas</span>",
            unsafe_allow_html=True,
        )
        sc1, sc2 = st.columns(2)
        with sc1:
            st.markdown(_lbl("Experienciador", "experienciador"), unsafe_allow_html=True)
            exp_semas = st.multiselect(
                "Experienciador",
                semas_vocab,
                key="sim_exp_semas",
                label_visibility="collapsed",
                placeholder="Elegir",
            )
        with sc2:
            st.markdown(_lbl("Fuente", "fuente"), unsafe_allow_html=True)
            fte_semas = st.multiselect(
                "Fuente",
                semas_vocab,
                key="sim_fte_semas",
                label_visibility="collapsed",
                placeholder="Elegir",
            )

    st.markdown(
        "<span style='font-size:0.92rem;color:var(--text-dim);'>Actantes</span>",
        unsafe_allow_html=True,
    )
    acol = st.columns(4)
    actante_sel: dict[str, str] = {}
    for i, key in enumerate(_ACTANTE_OPTS):
        with acol[i]:
            st.markdown(_lbl(_ACTANTE_LABEL[key], key), unsafe_allow_html=True)
            opts = [_CUALQUIERA, *(_ACTANTE_OPTS[key] or [])]
            actante_sel[key] = st.selectbox(
                _ACTANTE_LABEL[key],
                opts,
                key=f"sim_act_{key}",
                label_visibility="collapsed",
            )

    # ── Aplicar filtros ───────────────────────────────────────────────────────
    mask = pd.Series(True, index=df.index)
    if emo_sel:
        mask &= df["tipo_emocion_canonico"].isin(emo_sel)
    for key, val in actante_sel.items():
        if val != _CUALQUIERA:
            mask &= df[key] == val
    if exp_semas:
        mask &= df["experienciador_semas"].apply(lambda xs: set(exp_semas).issubset(set(xs)))
    if fte_semas:
        mask &= df["fuente_semas"].apply(lambda xs: set(fte_semas).issubset(set(xs)))
    if query.strip():
        matchers = parse_query(query)
        blob = (
            df["frase"].fillna("")
            + " "
            + df["experienciador"].fillna("")
            + " "
            + df["experienciador_canonico"].fillna("")
            + " "
            + df["fuente_inferencia"].fillna("")
            + " "
            + df["fuente_canonico"].fillna("")
            + " "
            + df["tipo_emocion_canonico"].fillna("")
        ).map(normalize)
        mask &= blob.map(lambda t: matches(t, matchers))

    res = df[mask].reset_index(drop=True)
    st.markdown(
        f"<p style='color:var(--text-dim);font-size:0.98rem;'>{len(res)} simulacro(s) "
        f"de {len(df)} emociones.</p>",
        unsafe_allow_html=True,
    )
    if res.empty:
        st.info("Sin simulacros para esa combinación de filtros.")
        return

    # ── Paginación ────────────────────────────────────────────────────────────
    n_pages = (len(res) - 1) // _PAGE + 1
    page = st.session_state.get("sim_page", 0)
    page = max(0, min(page, n_pages - 1))
    p1, p2, p3 = st.columns([1, 6, 1])
    with p1:
        if st.button("◀", key="sim_prev", disabled=page == 0, width="stretch"):
            st.session_state["sim_page"] = page - 1
            st.rerun()
    with p3:
        if st.button("▶", key="sim_next", disabled=page >= n_pages - 1, width="stretch"):
            st.session_state["sim_page"] = page + 1
            st.rerun()
    with p2:
        st.markdown(
            f"<p style='text-align:center;color:var(--dim);font-size:0.94rem;'>"
            f"página {page + 1} de {n_pages}</p>",
            unsafe_allow_html=True,
        )

    for _, row in res.iloc[page * _PAGE : (page + 1) * _PAGE].iterrows():
        _render_simulacro(row)


def _chip(label: str, value: str, role: str) -> str:
    """Chip de un actante, coloreado por su rol."""
    if not value or value == "ausente":
        return ""
    token = _ROLE_TOKEN.get(role, "rol-emocion")
    return (
        f"<span style='font-size:0.86rem;color:{styles.var(token)};"
        f"border:1px solid {styles.var_soft(token)};"
        f"border-radius:5px;padding:1px 7px;margin:2px 4px 2px 0;display:inline-block;'>"
        f"{html.escape(label)}: {html.escape(str(value))}</span>"
    )


def _render_simulacro(row: pd.Series) -> None:
    exp = row["experienciador_canonico"] or row["experienciador"] or "—"
    fte = row["fuente_canonico"] or row["fuente_inferencia"] or "—"
    emo = row["tipo_emocion_canonico"] or "—"

    with st.container(border=True):
        st.markdown(
            f"<div style='font-size:0.98rem;'>"
            f"<b style='color:{_color('experienciador')};'>{html.escape(str(exp))}</b> "
            f"<span style='color:{_color('emocion')};font-weight:600;'>"
            f"{html.escape(str(emo))}</span> "
            f"<span style='color:var(--dim);'>←</span> "
            f"<b style='color:{_color('fuente')};'>{html.escape(str(fte))}</b></div>"
            f"<div style='font-size:0.86rem;color:var(--dim);"
            f"font-family:var(--font-sans);margin-top:0.15rem;'>"
            f"{html.escape(str(row['codigo']))}·u{row['frase_idx']}·e{row['emocion_idx']}"
            f"</div>",
            unsafe_allow_html=True,
        )
        chips = (
            _chip("mediador", row["mediador"], "mediador")
            + _chip("v.normativo", row["verificador_normativo"], "verificador_normativo")
            + _chip(
                "v.observacional", row["verificador_observacional"], "verificador_observacional"
            )
            + _chip("op.modificación", row["operador_modificacion"], "operador_modificacion")
        )
        exp_s = ", ".join(row["experienciador_semas"])
        fte_s = ", ".join(row["fuente_semas"])
        if exp_s:
            chips += _chip("exp.semas", exp_s, "experienciador")
        if fte_s:
            chips += _chip("fte.semas", fte_s, "fuente")
        if chips:
            st.markdown(f"<div style='margin-top:0.35rem;'>{chips}</div>", unsafe_allow_html=True)
        if str(row["frase"]).strip():
            st.markdown(
                f"<div style='margin-top:0.4rem;padding:0.45rem 0.7rem;"
                f"background:var(--surface-sunken);border-radius:6px;font-size:0.98rem;"
                f"line-height:1.5;color:var(--text-soft);'>{html.escape(str(row['frase']))}</div>",
                unsafe_allow_html=True,
            )
