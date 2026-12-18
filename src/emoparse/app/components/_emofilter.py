# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.components._emofilter
#
#  Panel de filtros de emociones, común a las vistas. Ocho filtros básicos a la
#  vista y el resto plegado: por referente (experienciador / fuente) canónico,
#  por sema de cada uno y por las demás dimensiones de caracterización.
#
#  Semántica: dentro de un filtro, unión de los valores elegidos; entre filtros,
#  intersección. Un filtro sin elegir no restringe.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import unicodedata
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from emoparse.app import data, filtros
from emoparse.app._knowledge import semas_list

#: Dimensiones que sólo aparecen entre los filtros técnicos (columna, etiqueta, Literal).
_CARAC_DIMS: tuple[tuple[str, str, str], ...] = (
    ("intensidad", "Intensidad", "Intensidad"),
    ("duracion", "Duración", "TipoDuracion"),
    ("aspecto", "Aspecto", "Aspecto"),
    ("hipotetica", "Hipotética", "bool"),
    ("tipo_configuracion", "Configuración del simulacro", "TipoConfiguracion"),
    ("modo_existencia", "Modo de existencia (corridas anteriores)", "ModoExistenciaEmocion"),
)


def _fold(s: Any) -> str:
    txt = unicodedata.normalize("NFKD", str(s or ""))
    return "".join(c for c in txt if not unicodedata.combining(c)).strip().lower()


def _safe_opts(litname: str) -> list[str]:
    """Valores de un `Literal` del schema (única fuente de verdad del vocabulario)."""
    try:
        from typing import get_args

        from emoparse.core import schemas as _sc

        return [str(v) for v in get_args(getattr(_sc, litname))]
    except Exception:
        return []


def _dim_options(df: pd.DataFrame, col: str, litname: str) -> list[str]:
    """Opciones de una dimensión: las del schema, más cualquier valor presente."""
    opts = list(_safe_opts(litname))
    if col in df.columns:
        seen = {str(v) for v in df[col].dropna().unique() if str(v).strip()}
        for v in sorted(seen):
            if v not in opts:
                opts.append(v)
    return opts


def _uniq_list_col(df: pd.DataFrame, col: str) -> list[str]:
    """Valores distintos de una columna de listas (canónicos por emoción)."""
    out: set[str] = set()
    if col in df.columns:
        for v in df[col]:
            if isinstance(v, (list, tuple, set)):
                out.update(str(x) for x in v if str(x).strip())
    return sorted(out)


def _mask_list_col(df: pd.DataFrame, col: str, selected: list[str]) -> pd.Series:
    """Fila conservada si la lista de `col` interseca `selected`."""
    sel = set(selected)
    return df[col].apply(
        lambda v: bool(sel & set(v)) if isinstance(v, (list, tuple, set)) else False
    )


#: Lo elegido en los filtros básicos, que se conserva al pasar de una vista a otra.
_COMPARTIDOS = "ep_filtros"


def _guardar(columna: str, clave: str) -> None:
    st.session_state.setdefault(_COMPARTIDOS, {})[columna] = list(st.session_state[clave])


def _quitar() -> None:
    st.session_state[_COMPARTIDOS] = {}


def _basicos(df: pd.DataFrame, key: str, columnas: int, compartidos: bool) -> dict[str, list[str]]:
    """Dibuja los filtros básicos con datos y devuelve lo elegido por columna."""
    previos: dict[str, list[str]] = st.session_state.get(_COMPARTIDOS, {}) if compartidos else {}
    disponibles = []
    for filtro in filtros.BASICOS:
        opciones = filtros.opciones(df, filtro)
        # Lo elegido en otra vista se sigue viendo aunque acá no haya ningún caso.
        for valor in previos.get(filtro.columna, ()):
            opciones.setdefault(valor, filtro.valores.get(valor, valor))
        if opciones:
            disponibles.append((filtro, opciones))
    elegidos: dict[str, list[str]] = {}
    for inicio in range(0, len(disponibles), columnas):
        lugares = st.columns(columnas)
        for lugar, (filtro, opciones) in zip(lugares, disponibles[inicio:], strict=False):
            clave = f"{key}_b_{filtro.columna}"
            avisos: dict[str, Any] = {}
            if compartidos:
                st.session_state[clave] = previos.get(filtro.columna, [])
                avisos = {"on_change": _guardar, "args": (filtro.columna, clave)}
            elegidos[filtro.columna] = lugar.multiselect(
                filtro.etiqueta,
                list(opciones),
                format_func=opciones.__getitem__,
                placeholder="Todos",
                help=filtro.ayuda or None,
                key=clave,
                **avisos,
            )
    return elegidos


def filter_panel(
    df: pd.DataFrame,
    *,
    key: str,
    title: str | None = None,
    columnas: int = 4,
    compartidos: bool = True,
) -> pd.DataFrame:
    """Dibuja los filtros y devuelve las emociones que los cumplen.

    `df` debe venir de `data.get_emociones_filtrables`. Los filtros básicos valen
    para todas las vistas, salvo con `compartidos` en falso, que sirve para
    filtrar cada texto por su cuenta en una comparación. Los técnicos son siempre
    de la vista.
    """
    if df.empty:
        return df
    if title:
        st.markdown(f"##### {title}")
    out = filtros.aplicar(df, _basicos(df, key, columnas, compartidos))
    if set(df["rol_experienciador"]) == {"otro"}:
        st.caption(
            "Todos quedaron en «Otros actores»: falta la etapa `enunciation` o ningún "
            "experienciador coincide con el enunciador ni con los enunciatarios guardados."
        )
    semas_options = semas_list()

    with st.expander("Filtros técnicos"):
        c1, c2 = st.columns(2)
        with c1:
            exp_refs = st.multiselect(
                "Quién siente: referente",
                _uniq_list_col(df, "experienciador_canonicos"),
                key=f"{key}_expref",
                placeholder="Todos",
            )
            exp_semas = st.multiselect(
                "Quién siente: semas", semas_options, key=f"{key}_expsem", placeholder="Todos"
            )
        with c2:
            fte_refs = st.multiselect(
                "Fuente: referente",
                _uniq_list_col(df, "fuente_canonicos"),
                key=f"{key}_fteref",
                placeholder="Todas",
            )
            fte_semas = st.multiselect(
                "Fuente: semas", semas_options, key=f"{key}_ftesem", placeholder="Todos"
            )

        carac_sel: dict[str, list[str]] = {}
        cols = st.columns(2)
        for i, (col, label, lit) in enumerate(_CARAC_DIMS):
            opts = _dim_options(df, col, lit)
            if not opts or col not in df.columns:
                continue
            with cols[i % 2]:
                sel = st.multiselect(label, opts, key=f"{key}_{col}", placeholder="Todos")
            if sel:
                carac_sel[col] = sel

    if exp_refs:
        out = out[_mask_list_col(out, "experienciador_canonicos", exp_refs)]
    if exp_semas:
        out = out[_mask_list_col(out, "experienciador_semas", exp_semas)]
    if fte_refs:
        out = out[_mask_list_col(out, "fuente_canonicos", fte_refs)]
    if fte_semas:
        out = out[_mask_list_col(out, "fuente_semas", fte_semas)]
    for col, sel in carac_sel.items():
        folded = {_fold(v) for v in sel}
        out = out[out[col].apply(lambda v: _fold(v) in folded)]  # noqa: B023
    if len(out) < len(df):
        cuantas, quitar = st.columns([5, 1.2], vertical_alignment="center")
        cuantas.caption(f"Se ven {len(out)} de {len(df)} emociones.")
        if compartidos and any(st.session_state.get(_COMPARTIDOS, {}).values()):
            quitar.button("Quitar filtros", on_click=_quitar, key=f"{key}_quitar", width="stretch")
    return out


def filtro_plegado(
    db_path: Path, *, key: str, ayuda: str, columnas: int = 4
) -> tuple[pd.DataFrame, bool]:
    """Los mismos filtros detrás de un interruptor, para vistas que no son de emociones.

    Devuelve las emociones que los cumplen y si alguno está restringiendo algo.
    Arranca abierto cuando ya hay filtros puestos en otra vista.
    """
    emociones = data.get_emociones_filtrables(db_path)
    if emociones.empty:
        return emociones, False
    puestos = any(st.session_state.get(_COMPARTIDOS, {}).values())
    if not st.toggle("Filtrar por emociones", value=puestos, key=f"{key}_abrir", help=ayuda):
        return emociones, False
    vistas = filter_panel(emociones, key=key, columnas=columnas)
    return vistas, len(vistas) < len(emociones)


def filtrar_filas(
    db_path: Path, filas: list[dict[str, Any]], *, key: str, unidad: str = "unidad_idx"
) -> list[dict[str, Any]]:
    """Aplica el panel a filas de otra procedencia que identifican su emoción.

    Cada fila lleva `codigo`, el índice de su unidad y `emocion_idx`.
    """
    emociones = data.get_emociones_filtrables(db_path)
    if emociones.empty:
        return filas
    vistas = filter_panel(emociones, key=key)
    if len(vistas) == len(emociones):
        return filas
    claves = set(zip(vistas["codigo"], vistas["frase_idx"], vistas["emocion_idx"], strict=True))
    return [f for f in filas if (f["codigo"], f[unidad], f["emocion_idx"]) in claves]
