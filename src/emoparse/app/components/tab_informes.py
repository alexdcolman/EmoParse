# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.components.tab_informes
#
#  Informes: se elige una plantilla y qué incluye, y se lee el texto con sus
#  gráficos; cada cifra abre los textos que la sostienen. La lectura con un modelo externo está apagada.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import hashlib
from pathlib import Path

import streamlit as st

from emoparse.analysis import informes
from emoparse.app import exportar_informe, informe, lectura, precios
from emoparse.app.components._emofilter import filtro_plegado
from emoparse.app.components._posts import exportar
from emoparse.core.backend.exceptions import BackendError

_ALTO = 900
_MAXIMO_DE_GRUPOS = 400
#: Word e imágenes ya hechos, con la huella del informe al que corresponden.
_PREPARADO = "_inf_preparado"


def render(db_path: Path, original: Path) -> None:
    """Elige, escribe, exporta y, si se pide, manda a leer."""
    try:
        plantillas = informe.plantillas()
    except informes.PlantillaError as error:
        st.error(str(error))
        return
    posibles = {
        k: p
        for k, p in plantillas.items()
        if p.requiere != "posts" or not informe.falta(db_path, p)
    }
    cual = st.segmented_control(
        "Informe",
        list(posibles),
        default=next(iter(posibles)),
        format_func=lambda k: posibles[k].nombre,
        key="inf_plantilla",
        label_visibility="collapsed",
    ) or next(iter(posibles))
    plantilla = posibles[cual]
    st.caption(plantilla.descripcion)
    if falta := informe.falta(db_path, plantilla):
        st.info(falta)
        return
    plantilla = _que_incluye(plantilla)
    if not plantilla.secciones:
        st.info("Elegí al menos una sección.")
        return
    agrupar, comparar = _grupos(db_path, plantilla)
    emociones, filtradas = filtro_plegado(
        db_path, key="inf", ayuda="El informe cuenta sólo las emociones que cumplen los filtros."
    )
    if plantilla.requiere == "dos_grupos" and comparar is None:
        st.info("Elegí dos grupos distintos.")
        return
    subtitulo = original.stem + (", sólo con las emociones filtradas" if filtradas else "")
    try:
        escrito, unidades = informe.armar(
            db_path,
            plantilla,
            emociones=emociones,
            comparar=comparar,
            agrupar=agrupar,
            subtitulo=subtitulo,
        )
    except informes.PlantillaError as error:
        st.error(f"La plantilla tiene un problema. {error}")
        return
    documento = exportar_informe.a_pagina(escrito, unidades)
    _exportar(escrito, unidades, documento, f"{original.stem}_{plantilla.id}")
    if escrito.faltan:
        st.caption(
            "Sin gráfico: " + "; ".join(f"«{titulo}», {m}" for titulo, m in escrito.faltan) + "."
        )
    _incrustar(documento)
    _lectura(original, escrito)


def _grupos(
    db_path: Path, plantilla: informes.Plantilla
) -> tuple[str, tuple[informe.Grupo, informe.Grupo] | None]:
    """Con qué se agrupa y, para comparar, cuáles dos."""
    usa_grupos = plantilla.requiere == "dos_grupos" or any(
        o.cada == "grupos" for s in plantilla.secciones for o in s.oraciones
    )
    disponibles = informe.facetas(db_path)
    if not usa_grupos or not disponibles:
        return "", None
    columnas = st.columns(3 if plantilla.requiere == "dos_grupos" else [1, 2])
    agrupar = columnas[0].selectbox(
        "Agrupar por",
        list(disponibles),
        format_func=lambda k: disponibles[k].etiqueta,
        key="inf_agrupar",
    )
    if plantilla.requiere != "dos_grupos":
        return agrupar, None
    faceta = disponibles[agrupar]
    por_tamano = sorted(faceta.textos, key=lambda v: (-len(faceta.textos[v]), faceta.nombre(v)))
    opciones = por_tamano[:_MAXIMO_DE_GRUPOS]
    elegidos = [
        lugar.selectbox(
            titulo,
            opciones,
            index=i,
            format_func=faceta.nombre,
            key=f"inf_grupo_{i}_{agrupar}",
        )
        for i, (lugar, titulo) in enumerate(zip(columnas[1:], ("Uno", "Otro"), strict=True))
    ]
    if elegidos[0] == elegidos[1]:
        return agrupar, None
    uno, otro = ((faceta.nombre(v), tuple(sorted(faceta.textos[v]))) for v in elegidos)
    return agrupar, (uno, otro)


def _que_incluye(plantilla: informes.Plantilla) -> informes.Plantilla:
    """Deja elegir secciones y gráficos. Todo empieza incluido."""
    titulos = [s.titulo for s in plantilla.secciones]
    graficos = plantilla.graficos
    with st.popover("Elegir secciones y gráficos"):
        st.markdown("**Secciones**")
        sin_secciones = {
            t
            for i, t in enumerate(titulos)
            if not st.checkbox(t, value=True, key=f"inf_sec_{plantilla.id}_{i}")
        }
        st.markdown("**Gráficos**")
        sin_graficos = {
            g
            for g, explicacion in graficos.items()
            if not st.checkbox(explicacion.titulo, value=True, key=f"inf_gra_{plantilla.id}_{g}")
        }
    return plantilla.sin(sin_secciones, sin_graficos)


def _exportar(escrito: informes.Informe, unidades, documento: str, base: str) -> None:
    """La página al momento; Word y las imágenes, cuando se piden, porque tardan."""
    pagina, otros, texto, csv = st.columns(4)
    pagina.download_button(
        "Página interactiva (HTML)",
        documento,
        file_name=f"{base}.html",
        mime="text/html",
        key="inf_bajar_html",
        width="stretch",
        help="Se abre sin conexión. Para un PDF, abrila en el navegador y usá Imprimir.",
    )
    lista = _como_word(otros, escrito)
    texto.download_button(
        "Texto (Markdown)",
        informes.a_markdown(escrito),
        file_name=f"{base}.md",
        mime="text/markdown",
        key="inf_bajar_md",
        width="stretch",
    )
    with csv:
        exportar(
            informes.evidencias(escrito, unidades),
            f"{base}.csv",
            "inf_bajar_csv",
            "Sostén de cada cifra (CSV)",
            ancho="stretch",
        )
    if lista is None:
        return
    word, imagenes = lista
    uno, otro, _ = st.columns([1, 1, 2])
    uno.download_button(
        "Descargar Word",
        word,
        file_name=f"{base}.docx",
        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        key="inf_bajar_docx",
        type="primary",
        width="stretch",
        on_click="ignore",
    )
    if imagenes:
        otro.download_button(
            "Descargar imágenes (ZIP)",
            imagenes,
            file_name=f"{base}_graficos.zip",
            mime="application/zip",
            key="inf_bajar_zip",
            width="stretch",
            on_click="ignore",
        )


def _como_word(lugar, escrito: informes.Informe) -> tuple[bytes, bytes] | None:
    """Los archivos ya preparados para este mismo informe, o nada."""
    huella = hashlib.sha256(
        "".join(
            [informes.a_markdown(escrito), *(g.figura.to_json() for g in escrito.graficos)]
        ).encode("utf-8", "replace")
    ).hexdigest()
    pedido = lugar.button(
        "Preparar Word e imágenes" if escrito.graficos else "Preparar Word",
        key="inf_preparar",
        width="stretch",
        help="Word con los gráficos y su explicación, y las imágenes sueltas en buena resolución.",
    )
    if pedido:
        try:
            with st.spinner("Preparando los archivos…"):
                imagenes = exportar_informe.a_imagenes(escrito.graficos)
                st.session_state[_PREPARADO] = (
                    huella,
                    exportar_informe.a_docx(escrito, imagenes),
                    exportar_informe.a_zip(escrito, imagenes) if imagenes else b"",
                )
        except exportar_informe.FaltaComponente as falta:
            st.info(f"{falta} Se resuelve así, con el entorno del proyecto activado:")
            st.code(falta.comando, language="bash")
            return None
    guardado = st.session_state.get(_PREPARADO)
    return guardado[1:] if guardado and guardado[0] == huella else None


def _incrustar(documento: str) -> None:
    """El mismo documento que se descarga, con sus cifras que se pueden tocar."""
    if hasattr(st, "iframe"):
        st.iframe(documento, height=_ALTO)
    else:
        st.components.v1.html(documento, height=_ALTO, scrolling=True)


# ══════════════════════════════════════════════════════════════════════════════
#  Lectura con un modelo externo
# ══════════════════════════════════════════════════════════════════════════════


def _lectura(original: Path, escrito: informes.Informe) -> None:
    """Apagada hasta que se la pide. Muestra lo que se envía y el gasto máximo."""
    st.markdown("### Lectura con un modelo externo")
    previas = lectura.anteriores(original)
    if previas:
        _anteriores(previas)
    if not st.toggle(
        "Preparar una lectura",
        key="inf_lectura",
        help="Es opcional y cuesta dinero. No se envía nada hasta apretar «Enviar».",
    ):
        st.caption("Apagada. El informe de arriba no usa ningún modelo.")
        return
    try:
        lista = precios.leer()
    except ValueError as error:
        st.error(str(error))
        return
    if lista is None or not lista.modelos:
        st.info("Faltan los precios, que se usan para calcular el tope. Se bajan con:")
        st.code("emoparse precios --actualizar", language="bash")
        return
    if (dias := lista.dias()) > precios.VIGENCIA:
        st.warning(
            f"Los precios tienen {dias} días. Se actualizan con `emoparse precios --actualizar`."
        )
    izquierda, centro, derecha = st.columns([2, 1, 1])
    modelo = izquierda.selectbox(
        "Modelo",
        sorted(lista.modelos, key=lambda m: (lista.modelos[m].salida, m)),
        format_func=lambda m: (
            f"{m} (US$ {lista.modelos[m].entrada:g} y {lista.modelos[m].salida:g} por millón)"
        ),
        key="inf_modelo",
        help="Precio de entrada y de salida. La lista es de terceros: confirmalo con el proveedor.",
    )
    tope = centro.number_input(
        "Gasto máximo (US$)", 0.001, 5.0, 0.05, 0.01, format="%.3f", key="inf_tope"
    )
    salida = derecha.number_input(
        "Largo máximo (tokens)", lectura.SALIDA_MINIMA, 8000, 2500, 100, key="inf_salida"
    )
    precio = lista.modelos[modelo]
    texto = informes.a_markdown(escrito, referencias=False)
    cuenta = lectura.presupuestar(
        f"{lectura.instrucciones()}\n{texto}", precio, float(tope), int(salida)
    )
    with st.expander("Qué se envía"):
        st.caption(
            f"Las instrucciones y el informe, unos {cuenta.entrada} tokens. No se envían los "
            "textos del corpus, pero el informe nombra cuentas, actores y objetos."
        )
        st.code(
            f"{lectura.instrucciones()}\n\n---\n\n{texto}", language="markdown", wrap_lines=True
        )
    if not cuenta.alcanza:
        st.warning("Con ese tope no entra una lectura. Subilo o elegí un modelo más barato.")
        return
    st.markdown(
        f"Como máximo va a costar **US$ {cuenta.maximo:.4f}**, con hasta {cuenta.salida} tokens "
        "de respuesta."
    )
    if variable := lectura.falta_clave(precio):
        st.info("Falta la clave. Definila en la terminal y volvé a abrir el tablero:")
        st.code(f"export {variable}=TU_CLAVE\nemoparse app", language="bash")
        return
    if st.button("Enviar", type="primary", key="inf_enviar"):
        try:
            with st.spinner("Leyendo…"):
                lectura.leer(original, texto, escrito.titulo, modelo, precio, cuenta)
        except (BackendError, OSError, ValueError) as error:
            st.error(f"No se pudo leer: {error}")
            return
        st.rerun()


def _anteriores(previas: list[dict]) -> None:
    gastado = sum(float(p.get("dolares") or 0) for p in previas)
    elegida = st.selectbox(
        "Lecturas hechas",
        range(len(previas)),
        format_func=lambda i: (
            f"{previas[i]['fecha'][:16].replace('T', ' ')}, {previas[i]['informe']}, "
            f"{previas[i]['modelo']}"
        ),
        key="inf_previas",
    )
    previa = previas[elegida]
    st.caption(
        f"La escribió un modelo: hay que contrastarla con el informe. Costó US$ "
        f"{previa['dolares']:.4f}. Entre todas, US$ {gastado:.4f}."
    )
    if not previa.get("completa", True):
        st.warning("Se cortó al llegar al largo máximo.")
    with st.container(border=True):
        st.markdown(previa["texto"] or "La respuesta llegó vacía.")
