"""Piezas comunes de Redes y circulación: fichas de posts, páginas y definiciones."""

from __future__ import annotations

import html
from collections.abc import Mapping, Sequence

import pandas as pd
import streamlit as st

from emoparse.app.components._marcas import Tramo, marcar
from emoparse.app.etiquetas import Etiqueta, nombre
from emoparse.viz import foria as foria_viz

POR_PAGINA = 15


def ficha(
    quien: str,
    fecha: str,
    cuerpo: str,
    *,
    foria: object = None,
    datos: Sequence[str] = (),
    nota: str = "",
) -> str:
    """HTML de un post. `cuerpo` ya es HTML; lo demás se escapa.

    La barra y el chip de foria aparecen sólo si se conoce.
    """
    color = foria_viz.color(foria) if foria else "var(--border)"
    chip = (
        f"<span class='ep-foria' style='color:{color};border-color:{color};"
        f"background:{foria_viz.rgba(color, 0.12)};'>{foria_viz.etiqueta(foria)}</span>"
        if foria
        else ""
    )
    partes = [f"<span class='ep-post-handle'>{html.escape(quien)}</span>"] if quien else []
    if fecha:
        partes.append(f"<span>{html.escape(fecha[:16].replace('T', ' '))}</span>")
    partes += [chip, *(f"<span>{html.escape(d)}</span>" for d in datos if d)]
    return (
        f"<div class='ep-post' style='border-left-color:{color};'>"
        f"<div class='ep-post-head'>{''.join(partes)}</div>"
        f"<div class='ep-post-texto ep-marcas'>{cuerpo}</div>"
        + (f"<div class='ep-justif'>{html.escape(nota)}</div>" if nota else "")
        + "</div>"
    )


def mostrar(fichas: Sequence[str]) -> None:
    st.markdown("".join(fichas), unsafe_allow_html=True)


def pagina(total: int, key: str, por_pagina: int = POR_PAGINA) -> slice:
    """Selector de página; no aparece si todo entra en una."""
    paginas = (total - 1) // por_pagina + 1 if total else 1
    numero = 1
    if paginas > 1:
        numero = int(st.number_input(f"Página, de {paginas}", 1, paginas, 1, key=key))
    return slice((numero - 1) * por_pagina, numero * por_pagina)


def exportar(
    tabla: pd.DataFrame,
    archivo: str,
    key: str,
    etiqueta: str = "Exportar CSV",
    *,
    ancho: str = "content",
) -> None:
    st.download_button(
        etiqueta,
        tabla.to_csv(index=False).encode("utf-8-sig"),
        file_name=archivo,
        mime="text/csv",
        key=key,
        width=ancho,
    )


def definiciones(
    etiquetas: Mapping[str, Etiqueta], cuentas: Mapping[str, int] | None = None
) -> None:
    """Cada etiqueta con su cantidad, su definición y un ejemplo.

    Con `cuentas` muestra sólo las presentes, de mayor a menor, más las que el
    modelo haya agregado por su cuenta, que no tienen definición.
    """
    valores = list(etiquetas) if cuentas is None else sorted(cuentas, key=lambda v: -cuentas[v])
    filas = []
    for valor in valores:
        e = etiquetas.get(valor)
        cantidad = "" if cuentas is None else f"<td class='ep-cuenta'>{cuentas[valor]}</td>"
        filas.append(
            f"<tr><th>{html.escape(nombre(dict(etiquetas), valor))}</th>{cantidad}"
            f"<td>{html.escape(e.definicion) if e else 'Etiqueta que propuso el modelo.'}</td>"
            f"<td class='ep-ejemplo'>{html.escape(e.ejemplo) if e else ''}</td></tr>"
        )
    st.markdown(f"<table class='ep-definiciones'>{''.join(filas)}</table>", unsafe_allow_html=True)


def apariciones(usos: pd.DataFrame, key: str, etiquetas: dict[str, Etiqueta]) -> None:
    """Cada aparición de una marca, resaltada en su post, con su uso."""
    vista = usos.iloc[pagina(len(usos), key)]
    fichas = []
    for u in vista.itertuples(index=False):
        texto = str(u.texto or "")
        tramos = [Tramo(int(u.inicio), int(u.fin))] if pd.notna(u.inicio) else []
        cuerpo = marcar(texto, tramos) if texto else html.escape(str(u.codigo))
        uso = nombre(etiquetas, u.uso) if u.uso else "Sin analizar"
        fichas.append(
            ficha(
                str(u.quien or u.codigo),
                str(u.fecha or ""),
                cuerpo,
                foria=u.foria,
                datos=(uso, u.acoplamiento),
                nota=u.justificacion,
            )
        )
    mostrar(fichas)
