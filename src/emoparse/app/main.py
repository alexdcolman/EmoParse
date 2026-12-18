# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.main
#
#  Punto de entrada del tablero Streamlit.
#
#  Elige la corrida y el recorte, arma el menú a partir de `app.paginas` y
#  dibuja sólo la página abierta.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import html
import os
import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import replace
from pathlib import Path

import streamlit as st

from emoparse.app import data, recortes
from emoparse.app.components import elegir_recorte, inicio, run_selector
from emoparse.app.paginas import PAGINAS, REDES, SECCIONES, Contexto, Pagina, de_seccion
from emoparse.app.styles import CSS, FORIA_LEGEND

#: Directorio donde se almacenan los runs (.sqlite).
#: Puede configurarse vía variable de entorno; el valor por defecto
#: mantiene la convención estándar del proyecto.
_RUNS_DIR_ENV = "EMOPARSE_RUNS_DIR"
_DEFAULT_RUNS_DIR = "runs"

_REQUISITOS = {
    "posts": "una corrida de posts",
    "articulos": "una corrida de artículos periodísticos",
}


def main() -> None:
    """Punto de entrada principal del tablero."""
    st.set_page_config(page_title="EmoParse", layout="wide", initial_sidebar_state="expanded")
    st.html(CSS)
    runs_dir = Path(os.environ.get(_RUNS_DIR_ENV, _DEFAULT_RUNS_DIR))
    db_path = run_selector.render(runs_dir)
    if db_path is None:
        _sin_corridas(runs_dir)
        return
    try:
        stats = data.get_run_stats(db_path)
        indice = _indice(str(db_path), db_path.stat().st_mtime_ns)
    except (OSError, sqlite3.Error, ValueError) as error:
        st.error(f"No se puede leer la corrida {db_path.name}: {error}")
        return

    recorte = elegir_recorte.actual(db_path)
    codigos = recortes.resolver(indice, recorte)
    if not recorte.vacio and not codigos:
        st.warning("El recorte elegido ya no tiene textos en esta corrida. Se muestra todo.")
        recorte, codigos = recortes.Recorte(), indice.codigos
        elegir_recorte.usar(db_path, recorte)
    vista = db_path
    if len(codigos) < len(indice.codigos):
        try:
            vista = recortes.materializar(db_path, codigos)
        except (OSError, sqlite3.Error) as error:
            st.error(f"No se pudo preparar el recorte: {error}")
            return

    posts = data.has_posts(db_path)
    contexto = Contexto(
        corridas=runs_dir,
        original=db_path,
        vista=vista,
        posts=posts,
        articulos=stats.get("genre_id") == "articulo_periodistico",
    )
    destinos: dict[str, st.Page] = {}
    portada = st.Page(
        lambda: inicio.render(contexto, destinos), title="Inicio", url_path="inicio", default=True
    )
    for pagina in PAGINAS:
        destinos[pagina.id] = st.Page(
            _dibujante(pagina, contexto, destinos), title=pagina.nombre, url_path=pagina.id
        )
    abierta = st.navigation([portada, *destinos.values()], position="hidden")
    _menu(abierta, portada, destinos, contexto)
    _encabezado(db_path, stats, indice, recorte, len(codigos))
    abierta.run()


@st.cache_data(show_spinner=False, max_entries=8)
def _indice(db_path: str, _mtime: int) -> recortes.Indice:
    """Índice de textos; se recalcula cuando cambia el archivo de la corrida."""
    return recortes.indexar(Path(db_path))


def _sin_corridas(runs_dir: Path) -> None:
    """Sin corridas sólo tiene sentido reunir un corpus."""
    from emoparse.app.components import tab_adquirir

    st.markdown("# Todavía no hay corridas")
    st.markdown(
        f"Ejecutá `emoparse run` para crear una en `{runs_dir}/`. Si todavía no tenés un "
        "corpus, definilo acá."
    )
    tab_adquirir.render()


# ══════════════════════════════════════════════════════════════════════════════
#  Menú y encabezado
# ══════════════════════════════════════════════════════════════════════════════


def _menu(
    abierta: st.Page, portada: st.Page, destinos: Mapping[str, st.Page], contexto: Contexto
) -> None:
    """Secciones en la barra lateral; sólo se despliega la que está abierta."""
    actual = next((p for p in PAGINAS if destinos[p.id].url_path == abierta.url_path), None)
    with st.sidebar, st.container(key="ep_menu"):
        st.page_link(portada, label="Inicio")
        for i, seccion in enumerate(SECCIONES):
            paginas = [p for p in de_seccion(seccion) if contexto.admite(p)]
            if not paginas:
                continue
            activa = actual is not None and actual.seccion == seccion
            with st.container(key=f"ep_{'activa' if activa else 'seccion'}_{i}"):
                st.page_link(destinos[paginas[0].id], label=seccion)
            if activa and len(paginas) > 1:
                with st.container(key=f"ep_sub_{i}"):
                    for pagina in paginas:
                        st.page_link(destinos[pagina.id], label=pagina.titulo)


def _encabezado(
    db_path: Path,
    stats: dict[str, object],
    indice: recortes.Indice,
    recorte: recortes.Recorte,
    textos: int,
) -> None:
    """Qué corrida y qué textos se están mirando, visible en todas las páginas."""
    izquierda, derecha = st.columns([5, 1.2], vertical_alignment="center")
    total = len(indice.codigos)
    de_cuantos = f"{total} texto{'s' if total != 1 else ''}"
    cuantos = de_cuantos if textos == total else f"{textos} de {de_cuantos}"
    izquierda.markdown(
        f"<div class='ep-contexto'>{html.escape(_identidad(db_path, stats))}"
        f" · recorte: <b>{html.escape(recortes.describir(indice, recorte))}</b>"
        f" ({cuantos})</div>",
        unsafe_allow_html=True,
    )
    if derecha.button("Cambiar recorte", width="stretch", key="ep_cambiar_recorte"):
        elegir_recorte.abrir(db_path, indice)
    st.markdown("<hr class='ep-regla'>", unsafe_allow_html=True)


def _identidad(db_path: Path, stats: dict[str, object]) -> str:
    """Nombre de la corrida y su género, persistido o inferido."""
    genero = data.format_run_genre_label(stats)
    return db_path.stem if genero == "—" else f"{db_path.stem} · {genero}"


# ══════════════════════════════════════════════════════════════════════════════
#  Páginas
# ══════════════════════════════════════════════════════════════════════════════


def _dibujante(
    pagina: Pagina, contexto: Contexto, destinos: Mapping[str, st.Page]
) -> Callable[[], None]:
    return lambda: _dibujar(pagina, contexto, destinos)


def _procedencia(pagina: Pagina, contexto: Contexto, destinos: Mapping[str, st.Page]) -> None:
    """Qué etapas producen lo que se ve, con un camino para editar sus textos."""
    from emoparse.app import etapas

    hechas = etapas.con_resultados(contexto.original)
    propias = [etapas.ETAPAS[e] for e in pagina.etapas if e in hechas]
    if not propias:
        return
    with st.popover("De dónde sale", width="stretch"):
        st.caption("Etapas que producen lo que muestra esta página.")
        for etapa in propias:
            st.markdown(f"**{etapa.nombre}.** {etapa.decide}")
            if st.button("Ver y editar sus textos", key=f"ep_etapa_{etapa.id}"):
                st.session_state["edi_etapa"] = etapa.id
                st.switch_page(destinos["edicion"])


def _dibujar(
    pagina: Pagina, contexto: Contexto, destinos: Mapping[str, st.Page] | None = None
) -> None:
    """Título, cómo leerla y contenido de la página abierta."""
    titulo, procedencia = st.columns([5, 1.2], vertical_alignment="center")
    titulo.markdown(f"# {pagina.nombre}")
    if destinos and pagina.etapas and contexto.admite(pagina):
        with procedencia:
            _procedencia(pagina, contexto, destinos)
    st.markdown(f"<p class='ep-lectura'>{pagina.lectura}</p>", unsafe_allow_html=True)
    if not contexto.admite(pagina):
        st.info(f"Esta vista necesita {_REQUISITOS[pagina.requiere]}.")
        return
    if not pagina.lista:
        st.info("En preparación.")
        st.markdown(f"**Qué va a mostrar.** {pagina.va_a_mostrar}")
        st.markdown(f"**Mientras tanto.** {pagina.mientras_tanto}")
        return
    if not pagina.recorte and contexto.vista != contexto.original:
        st.caption(f"Esta vista no aplica el recorte. {pagina.motivo_completo}")
    if pagina.foria:
        st.markdown(FORIA_LEGEND, unsafe_allow_html=True)
    parte = pagina.partes[0]
    if len(pagina.partes) > 1:
        etiquetas = {p.etiqueta: p for p in pagina.partes}
        elegida = st.segmented_control(
            "Vista",
            list(etiquetas),
            default=parte.etiqueta,
            label_visibility="collapsed",
            key=f"ep_parte_{pagina.id}",
        )
        parte = etiquetas.get(elegida or "", parte)
    if pagina.seccion == REDES:
        vista = elegir_recorte.por_tipo_de_discurso(contexto.vista)
        contexto = replace(contexto, vista=vista)
    parte.cargar()(*(getattr(contexto, dato) for dato in parte.datos))


if __name__ == "__main__":
    main()
