# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.components.tab_hilos
#
#  Tab Hilos y citas: árbol conversacional navegable y vista de la
#  redocumentación (citas y reposts con comentario) del corpus entero.
#
#  Las dos vistas comparten el render de post porque son el mismo objeto
#  leído por dos criterios distintos: una respuesta pertenece a un hilo, una
#  cita no lo crea. Sin la segunda vista, los resultados de la stage
#  `reframing` quedan fuera de alcance del dashboard.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import html
import textwrap
from pathlib import Path

import pandas as pd
import streamlit as st

from emoparse.app import data
from emoparse.app.components import _posts
from emoparse.app.components._emofilter import filtro_plegado
from emoparse.app.etiquetas import AFECTO_CITADO, REENCUADRE
from emoparse.viz import foria as foria_viz

#: Tamaño de página de la vista de citas (el corpus entero no se pinta).
_PAGINA = 25

#: Sangría por nivel del árbol y tope de niveles indentados: más allá, el
#: ancho útil se come el texto de los posts.
_SANGRIA_PX = 22
_NIVEL_MAX = 8

#: Sobre qué se clasificó cada cita. Lo calcula la stage, no el modelo.
_EVIDENCIA: dict[str, str] = {
    "en_corpus": "el post citado, en el corpus",
    "embebida": "la copia que trae la cita",
    "ausente": "sólo el comentario",
}

#: Nombre visible del tipo de post.
_TIPOS = {"original": "original", "reply": "respuesta", "quote": "cita", "repost": "reposteo"}


# ══════════════════════════════════════════════════════════════════════════════
#  Vista de hilo
# ══════════════════════════════════════════════════════════════════════════════


def render(db_path: Path) -> None:
    """Árbol de una conversación, ordenado por descendencia."""
    col_inc, col_sel = st.columns([1, 3])
    with col_inc:
        incluir_solos = st.toggle(
            "Incluir posts sin respuestas",
            value=False,
            key="hilos_solos",
            help="Una cita o un reposteo no abren conversación: quedan como hilo de un solo post.",
        )
    df_hilos = data.get_hilos(db_path, min_posts=1 if incluir_solos else 2)
    if df_hilos.empty:
        st.info("El corpus no tiene conversaciones registradas.")
        return

    primeros = data.get_posts_con_foria(db_path)
    opciones = {_titulo_de_hilo(h, primeros): h["conversacion_id"] for _, h in df_hilos.iterrows()}
    with col_sel:
        etiqueta = st.selectbox("Conversación", list(opciones), key="hilos_conv")
    conversacion_id = opciones[etiqueta]

    df_posts = data.get_posts_de_hilo(db_path, conversacion_id)
    if df_posts.empty:
        st.warning("Sin posts capturados para esa conversación.")
        return

    emociones, filtradas = filtro_plegado(
        db_path,
        key="hilos",
        ayuda="Los posts sin esas emociones se ven más claros, para no cortar la conversación.",
    )
    cumplen = set(emociones["codigo"]) if filtradas else None
    citados, emociones = _citados_de(db_path, df_posts)
    cuantos = f"Posts: {len(df_posts)}."
    if cumplen is not None:
        cuantos += f" Cumplen los filtros: {df_posts['post_id'].isin(cumplen).sum()}."
    st.caption(cuantos)
    for post, nivel in _orden_arbol(df_posts):
        _render_post(
            db_path,
            post,
            nivel=nivel,
            citados=citados,
            emociones=emociones,
            aparte=cumplen is not None and str(post["post_id"]) not in cumplen,
        )


# ══════════════════════════════════════════════════════════════════════════════
#  Citas y reposteos
# ══════════════════════════════════════════════════════════════════════════════


def render_citas(db_path: Path) -> None:
    """Posts que citan o repostean, con qué hacen con lo citado."""
    df = data.get_posts_citadores(db_path)
    if df.empty:
        st.info("Ningún post de estos textos cita o repostea a otro.")
        return
    emociones, filtradas = filtro_plegado(
        db_path, key="citas", ayuda="Deja las citas hechas con alguna de esas emociones."
    )
    if filtradas:
        df = df[df["post_id"].isin(set(emociones["codigo"]))]
    for columna, campo in (
        ("operacion", "operacion"),
        ("afecto", "emociones_citadas"),
        ("evidencia", "evidencia_citada"),
    ):
        df[columna] = [
            str(r.get(campo) or "") if isinstance(r, dict) else "" for r in df["reframing"]
        ]
    # `ninguna` es el valor de corridas viejas.
    df["afecto"] = df["afecto"].replace("ninguna", "no_retomadas")
    errores = df.get("reframing_error", pd.Series(None, index=df.index)).notna()
    df["estado"] = [
        "Con reencuadre" if o else "Con error" if e else "Sin analizar"
        for o, e in zip(df["operacion"], errores, strict=True)
    ]
    _definir(df)

    st.markdown("### Leer las citas")
    elegidos = {}
    lugares = st.columns(4)
    for lugar, (columna, titulo, valores) in zip(
        lugares,
        (
            ("operacion", "Qué hace", {o: e.nombre for o, e in REENCUADRE.items()}),
            (
                "afecto",
                "Con las emociones citadas",
                {o: e.nombre for o, e in AFECTO_CITADO.items()},
            ),
            ("evidencia", "Se decidió con", _EVIDENCIA),
            ("estado", "Estado", {}),
        ),
        strict=True,
    ):
        presentes = [v for v in dict.fromkeys([*valores, *df[columna]]) if v in set(df[columna])]
        elegidos[columna] = lugar.multiselect(
            titulo,
            [v for v in presentes if v],
            format_func=lambda v, nombres=valores: nombres.get(v, v),
            placeholder="Todo",
            key=f"citas_{columna}",
        )
    for columna, valores in elegidos.items():
        if valores:
            df = df[df[columna].isin(valores)]
    if df.empty:
        st.info("Ninguna cita cumple los filtros.")
        return
    cuantas, derecha = st.columns([4, 1.3], vertical_alignment="bottom")
    cuantas.caption(f"Citas y reposteos: {len(df)}.")
    with derecha:
        _posts.exportar(_para_exportar(df), "citas.csv", "citas_exportar", ancho="stretch")
    vista = df.iloc[_posts.pagina(len(df), "citas_pagina", _PAGINA)]
    citados, citadas = _citados_de(db_path, vista)
    for _, post in vista.iterrows():
        _render_post(db_path, post, nivel=0, citados=citados, emociones=citadas)


def _definir(df: pd.DataFrame) -> None:
    """Qué quiere decir cada etiqueta y cuántas citas la tienen."""
    clasificadas = df[df["operacion"] != ""]
    if clasificadas.empty:
        st.info("Falta analizar las citas: se hace con la etapa `reframing`.")
        return
    st.markdown("### Qué hacen con lo que citan")
    st.caption(
        f"Analizadas: {len(clasificadas)} de {len(df)}. Los reposteos sin comentario no se "
        "analizan. Los ejemplos son inventados."
    )
    _posts.definiciones(REENCUADRE, clasificadas["operacion"].value_counts().to_dict())
    afectos = clasificadas[clasificadas["afecto"] != ""]["afecto"].value_counts().to_dict()
    if afectos:
        st.markdown("### Qué hacen con las emociones de lo citado")
        _posts.definiciones(AFECTO_CITADO, afectos)


def _para_exportar(df: pd.DataFrame) -> pd.DataFrame:
    columnas = {
        "post_id": "post",
        "autor_handle": "cuenta",
        "fecha": "fecha",
        "texto": "texto",
        "citado_autor": "cuenta_citada",
        "citado_texto": "texto_citado",
        "operacion": "reencuadre",
        "afecto": "emociones_citadas",
        "evidencia": "evidencia",
        "estado": "estado",
    }
    return df[[c for c in columnas if c in df]].rename(columns=columnas)


# ══════════════════════════════════════════════════════════════════════════════
#  Ordenamiento
# ══════════════════════════════════════════════════════════════════════════════


def _titulo_de_hilo(hilo: pd.Series, posts: dict[str, dict]) -> str:
    """Cómo empieza la conversación y cuántos posts tiene."""
    raiz = posts.get(str(hilo["post_raiz"]))
    inicio = str(hilo["conversacion_id"])
    if raiz:
        texto = textwrap.shorten(str(raiz.get("texto") or ""), 70, placeholder="…")
        inicio = f"{raiz['autor_handle']}: {texto}"
    return f"{inicio} ({hilo['n_posts']} posts)"


def _orden_arbol(df: pd.DataFrame) -> list[tuple[pd.Series, int]]:
    """Ordena los posts por descendencia (recorrido en profundidad).

    El orden por fecha con sangría por `profundidad` intercala ramas: una
    respuesta tardía a la raíz queda antes que la continuación de otra rama.
    Acá el nivel se calcula sobre el árbol efectivamente capturado, lo que
    además da profundidad a los huérfanos (que la traen nula).
    """
    posts = {str(r["post_id"]): r for _, r in df.iterrows()}
    hijos: dict[str, list[str]] = {pid: [] for pid in posts}
    raices: list[str] = []
    for pid, row in posts.items():
        padre = str(row.get("en_respuesta_a") or "").strip()
        if padre and padre != pid and padre in posts:
            hijos[padre].append(pid)
        else:
            raices.append(pid)

    def clave(pid: str) -> tuple[str, str]:
        return (str(posts[pid].get("fecha") or ""), pid)

    orden: list[tuple[pd.Series, int]] = []
    vistos: set[str] = set()
    pila = [(pid, 0) for pid in sorted(raices, key=clave, reverse=True)]
    while pila:
        pid, nivel = pila.pop()
        if pid in vistos:  # corta ciclos en cadenas anómalas de respuesta
            continue
        vistos.add(pid)
        orden.append((posts[pid], nivel))
        for hijo in sorted(hijos[pid], key=clave, reverse=True):
            pila.append((hijo, nivel + 1))

    # Un ciclo de respuestas deja posts sin raíz alcanzable: se anexan al pie
    # antes que perderlos de la vista.
    for pid in sorted(set(posts) - vistos, key=clave):
        orden.append((posts[pid], 0))
    return orden


def _citados_de(
    db_path: Path,
    df: pd.DataFrame,
) -> tuple[dict[str, dict], dict[str, list[dict]]]:
    """Posts citados por los de la vista y sus emociones, en dos consultas.

    Las emociones solo existen para los citados que son unidad del corpus:
    un citado leído de la copia embebida nunca pasó por `emotions`.
    """
    referencias: list[str] = []
    for col in ("cita_a", "reposteo_a"):
        if col in df.columns:
            referencias += [str(v) for v in df[col].dropna().tolist()]
    citados = data.get_posts_por_id(db_path, referencias)
    emociones = data.get_emociones_de_posts(db_path, citados)
    return citados, emociones


# ══════════════════════════════════════════════════════════════════════════════
#  Render de post
# ══════════════════════════════════════════════════════════════════════════════


def _render_post(
    db_path: Path,
    post: pd.Series,
    nivel: int,
    citados: dict[str, dict],
    emociones: dict[str, list[dict]],
    aparte: bool = False,
) -> None:
    """Un post: cabecera con foria y reencuadre, texto, cita y adjuntos."""
    foria = post.get("foria_dominante")
    color = foria_viz.color(foria)
    sangria = min(nivel, _NIVEL_MAX) * _SANGRIA_PX
    texto = str(post.get("texto") or "").strip() or "(reposteo sin texto)"

    partes = [
        f"<span class='ep-post-handle'>{html.escape(str(post['autor_handle']))}</span>",
        f"<span>{_tipo_visible(post.get('tipo'))}</span>",
        _chip_foria(foria, color),
    ]
    partes += _chips_reframing(post)

    cuerpo = (
        f"<div class='ep-post{' ep-aparte' if aparte else ''}' style='margin-left:{sangria}px;"
        f"border-left-color:{color};'>"
        f"<div class='ep-post-head'>{''.join(partes)}</div>"
        f"<div class='ep-post-texto'>{html.escape(texto)}</div>"
        f"{_bloque_citado(post, citados, emociones)}"
        f"{_bloque_justificacion(post)}"
        "</div>"
    )
    st.markdown(cuerpo, unsafe_allow_html=True)
    _render_media(db_path, str(post["post_id"]), sangria)


def _tipo_visible(tipo: object) -> str:
    return html.escape(_TIPOS.get(str(tipo or "original"), str(tipo)))


def _chip_foria(foria: object, color: str) -> str:
    """Chip con el nombre de la foria, del mismo color que la barra."""
    if not foria:
        return "<span>sin emociones</span>"
    return (
        f"<span class='ep-foria' style='color:{color};border-color:{color};"
        f"background:{foria_viz.rgba(color, 0.15)};'>"
        f"{foria_viz.icono(foria)} {foria_viz.etiqueta(foria)}</span>"
    )


def _chips_reframing(post: pd.Series) -> list[str]:
    """Qué hace el post con lo que cita; la definición aparece al pasar el cursor."""
    reframing = post.get("reframing")
    if isinstance(reframing, dict):
        operacion = str(reframing.get("operacion") or "ambigua")
        etiqueta = REENCUADRE.get(operacion, REENCUADRE["ambigua"])
        chips = [
            f"<span class='ep-op ep-op-{html.escape(operacion)}' "
            f"title='{html.escape(etiqueta.definicion)}'>{etiqueta.nombre}</span>"
        ]
        afecto = str(reframing.get("emociones_citadas") or "").replace("ninguna", "no_retomadas")
        if afecto in AFECTO_CITADO:
            chips.append(
                f"<span title='{html.escape(AFECTO_CITADO[afecto].definicion)}'>"
                f"Emociones citadas: {AFECTO_CITADO[afecto].nombre.lower()}</span>"
            )
        return chips
    if post.get("reframing_error"):
        return ["<span>Reencuadre con error</span>"]
    if post.get("cita_a") or (post.get("reposteo_a") and str(post.get("texto") or "").strip()):
        return ["<span>Reencuadre sin analizar</span>"]
    return []


def _bloque_citado(
    post: pd.Series,
    citados: dict[str, dict],
    emociones: dict[str, list[dict]] | None = None,
) -> str:
    """Bloque embebido del post citado o reposteado.

    Sin el citado, la operación clasificada no se puede leer: se afirma que
    hay denuncia sin mostrar qué se denuncia. Se distinguen tres situaciones,
    porque no significan lo mismo para el análisis:

    - el citado es unidad del corpus: se muestra con su foria;
    - no lo es, pero el citador trae su texto embebido: se muestra el texto
      y se aclara que está fuera del corpus (no tiene emociones ni foria
      porque nunca pasó por el pipeline);
    - no hay ni una cosa ni la otra: cita perdida.
    """
    referencia = post.get("cita_a") or post.get("reposteo_a")
    if not referencia:
        return ""
    etiqueta = "cita a" if post.get("cita_a") else "repostea a"

    citado = citados.get(str(referencia))
    if citado is not None:
        color = foria_viz.color(citado.get("foria_dominante"))
        return _quote_html(
            color,
            f"{etiqueta} {html.escape(str(citado.get('autor_handle') or '?'))}",
            str(citado.get("texto") or "").strip() or "(sin texto)",
            _chips_emociones((emociones or {}).get(str(referencia))),
        )

    embebido = post.get("cita_embebida")
    if isinstance(embebido, dict):
        return _quote_html(
            foria_viz.FORIA_COLORS[None],
            f"{etiqueta} {html.escape(str(embebido.get('autor_handle') or '?'))}"
            " · <i>fuera del corpus</i>",
            str(embebido.get("texto") or ""),
        )

    return (
        f"<div class='ep-quote'><span class='ep-quote-head'>{etiqueta} "
        f"{html.escape(str(referencia))} · no capturado</span></div>"
    )


def _quote_html(
    color: str,
    encabezado: str,
    texto: str,
    extra: str = "",
) -> str:
    """Bloque de cita con su barra de color, su encabezado y su análisis."""
    return (
        f"<div class='ep-quote' style='border-left:3px solid {color};'>"
        f"<span class='ep-quote-head'>{encabezado}</span><br>"
        f"<span class='ep-quote-texto'>{html.escape(texto)}</span>"
        f"{extra}</div>"
    )


def _chips_emociones(emociones: list[dict] | None) -> str:
    """Emociones detectadas en el citado, con su experienciador y su fuente.

    Decir que el citador semiotiza un afecto y no mostrar cuál obliga a
    creerle a la clasificación. Solo aparecen cuando el citado es unidad del
    corpus: es la única situación en que están analizadas.
    """
    if not emociones:
        return ""
    chips = []
    for e in emociones:
        color = foria_viz.color(e.get("foria"))
        fuente = str(e.get("fuente") or "")
        detalle = str(e.get("experienciador", "?"))
        if fuente:
            detalle += f", ante {fuente}"
        chips.append(
            f"<span class='emo-chip' style='color:{color};"
            f"border-color:{foria_viz.rgba(color, 0.45)};"
            f"background:{foria_viz.rgba(color, 0.12)};'>"
            f"{html.escape(str(e.get('tipo', '?')))}"
            f"<span style='color:var(--dim);'> · {html.escape(detalle)}</span>"
            "</span>"
        )
    return (
        "<div style='margin-top:0.35rem;display:flex;flex-wrap:wrap;"
        f"gap:0.15rem;'>{''.join(chips)}</div>"
    )


def _bloque_justificacion(post: pd.Series) -> str:
    """Justificación del reframing, en segundo plano tipográfico."""
    reframing = post.get("reframing")
    if not isinstance(reframing, dict):
        return ""
    justificacion = str(reframing.get("justificacion") or "").strip()
    if not justificacion:
        return ""
    return f"<div class='ep-justif'>{html.escape(justificacion)}</div>"


def _render_media(db_path: Path, post_id: str, sangria: int) -> None:
    """Descripciones de los adjuntos del post, si `vision_describe` corrió."""
    for m in data.get_media_of_post(db_path, post_id):
        payload = m.get("descripcion_payload")
        if not isinstance(payload, dict):
            continue
        tipo = html.escape(str(payload.get("tipo_imagen") or "imagen"))
        descripcion = html.escape(str(payload.get("descripcion") or "")[:220])
        st.markdown(
            f"<div class='ep-media' style='margin-left:"
            f"{sangria + _SANGRIA_PX}px;'>🖼 [{tipo}] {descripcion}</div>",
            unsafe_allow_html=True,
        )
