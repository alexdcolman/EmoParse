"""Selección múltiple cuyo valor inicial depende de los textos a la vista."""

from __future__ import annotations

from collections.abc import Callable

import streamlit as st


def multiple(
    etiqueta: str,
    opciones: list[str],
    *,
    inicial: int,
    key: str,
    nombre: Callable[[str], str] = str,
) -> list[str]:
    """Selector múltiple que arranca con las primeras `inicial` opciones.

    Si cambian las opciones (otra corrida u otro recorte), conserva lo que siga
    existiendo y, si no queda nada, vuelve al arranque. El valor se escribe en el
    estado porque un `default` nuevo no actualiza un selector que ya está dibujado.
    """
    marca = f"{key}__opciones"
    if key not in st.session_state or st.session_state.get(marca) != opciones:
        vigentes = [v for v in st.session_state.get(key, ()) if v in opciones]
        st.session_state[key] = vigentes or opciones[:inicial]
        st.session_state[marca] = list(opciones)
    return st.multiselect(etiqueta, opciones, key=key, placeholder="Elegir", format_func=nombre)
