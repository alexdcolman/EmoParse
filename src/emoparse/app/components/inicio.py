# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.components.inicio
#
#  Portada: las preguntas que el tablero puede responder y qué falta revisar.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

from collections.abc import Mapping

import streamlit as st

from emoparse.app import data
from emoparse.app.paginas import PORTADA, Contexto, Pagina, de_portada


def render(contexto: Contexto, destinos: Mapping[str, st.Page]) -> None:
    """Dibuja los grupos de preguntas en dos columnas y la franja de control."""
    st.markdown("# ¿Qué querés ver?")
    st.markdown(
        "<p class='ep-lectura'>Elegí una pregunta. Las vistas usan el mismo recorte del "
        "corpus, que podés cambiar arriba en cualquier momento.</p>",
        unsafe_allow_html=True,
    )
    for inicio in range(0, len(PORTADA), 2):
        for lugar, (titulo, secciones) in zip(
            st.columns(2, gap="large"), PORTADA[inicio : inicio + 2], strict=False
        ):
            with lugar:
                _grupo(titulo, de_portada(secciones), contexto, destinos)
    _franja(contexto)


def _grupo(
    titulo: str,
    paginas: tuple[Pagina, ...],
    contexto: Contexto,
    destinos: Mapping[str, st.Page],
) -> None:
    st.markdown(f"<div class='ep-grupo'>{titulo}</div>", unsafe_allow_html=True)
    disponibles = [p for p in paginas if contexto.admite(p)]
    if not disponibles:
        st.caption("Esta corrida no tiene posts ni redes calculadas.")
    for pagina in disponibles:
        with st.container(key=f"ep_pregunta_{pagina.id}"):
            st.page_link(destinos[pagina.id], label=pagina.pregunta)
            clase, aclaracion = (
                ("ep-destino", "") if pagina.lista else ("ep-destino-falta", ", en preparación")
            )
            st.markdown(
                f"<span class='{clase}'>{pagina.nombre}{aclaracion}</span>",
                unsafe_allow_html=True,
            )


def _franja(contexto: Contexto) -> None:
    """Lo que conviene saber antes de interpretar los resultados."""
    control = data.get_control(contexto.original)
    partes = []
    if control["errores"]:
        partes.append(f"<b>{control['errores']}</b> unidades con error en alguna etapa")
    if control["pendientes"]:
        partes.append(f"<b>{control['pendientes']}</b> unidades sin terminar")
    if control["objetadas"]:
        partes.append(f"<b>{control['objetadas']}</b> emociones objetadas por el juez automático")
    if control["referentes"]:
        partes.append(f"<b>{control['referentes']}</b> vínculos de referentes sin revisar")
    texto = "; ".join(partes) or "no hay errores ni alertas registradas"
    st.markdown(
        f"<div class='ep-franja'><b>Antes de interpretar:</b> {texto}.</div>",
        unsafe_allow_html=True,
    )
