# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.components.tab_revisar_posiciones
#
#  Revisión de posicionamientos: el texto con cada evidencia numerada y, al
#  lado, una ficha por posición. Lo que propuso el modelo no se modifica: cada
#  decisión se guarda aparte y se puede deshacer.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import html
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from emoparse.analysis.valoraciones import ORIENTACIONES
from emoparse.app import data
from emoparse.app.components._marcas import Tramo, marcar, ubicar
from emoparse.app.components.tab_valoraciones import REVISIONES, explicar_que_falta
from emoparse.storage.db import Database
from emoparse.storage.valoraciones import RevisionRepository

_POR_PAGINA = 5
_MODOS = ("Falta revisar", "Con posiciones", "Todas las unidades")
_RESPONSABLES = {
    "enunciador": "Quien enuncia",
    "otro_actor": "Otra voz, con nombre",
    "indeterminado": "No se puede determinar",
}


def render(db_path: Path) -> None:
    """Recorre las unidades de la corrida y guarda cada decisión al momento."""
    unidades = data.get_valoracion_unidades(db_path)
    if unidades.empty:
        explicar_que_falta(db_path)
        return
    unidades = unidades[unidades["estado"] == "analizada"]
    posiciones = data.get_posiciones(db_path, con_rechazadas=True)
    total = len(posiciones)
    faltan = int((posiciones["revision"] == "sin_revisar").sum()) if total else 0
    st.progress(
        1 - faltan / total if total else 1.0,
        text=f"Revisadas {total - faltan} de {total} posiciones",
    )
    if sueltas := data.get_revisiones_sueltas(db_path):
        st.caption(
            f"{sueltas} decisiones corresponden a posiciones que el último análisis ya no propone. "
            "Se conservan, por si vuelven a aparecer."
        )

    modo, titulo = _elegir(db_path, unidades)
    visibles = _visibles(unidades, posiciones, modo, titulo)
    if visibles.empty:
        st.success(
            "No queda nada por revisar acá."
            if modo == _MODOS[0]
            else "No hay unidades para mostrar."
        )
        return
    paginas = (len(visibles) - 1) // _POR_PAGINA + 1
    pagina = 1
    if paginas > 1:
        pagina = int(
            st.number_input(f"Página, de {paginas}", 1, paginas, 1, key=f"rvp_pagina_{modo}")
        )
    titulos = data.codigo_labels(db_path)
    vista = visibles.iloc[(pagina - 1) * _POR_PAGINA : pagina * _POR_PAGINA]
    for unidad in vista.itertuples(index=False):
        propias = posiciones
        if total:
            propias = posiciones[
                (posiciones["codigo"] == unidad.codigo) & (posiciones["indice"] == unidad.indice)
            ]
        _unidad(db_path, unidad, propias, titulos.get(unidad.codigo, unidad.codigo))


def _elegir(db_path: Path, unidades: pd.DataFrame) -> tuple[str, str]:
    izquierda, derecha = st.columns([1.3, 1], vertical_alignment="bottom")
    modo = izquierda.segmented_control(
        "Mostrar",
        _MODOS,
        default=_MODOS[0],
        key="rvp_modo",
        help="«Todas las unidades» sirve para agregar lo que el modelo no encontró.",
    )
    titulos = data.codigo_labels(db_path)
    codigos = list(dict.fromkeys(unidades["codigo"]))
    elegido = derecha.selectbox(
        "Texto",
        ["", *codigos],
        format_func=lambda c: titulos.get(c, c) if c else "Todos",
        key="rvp_texto",
    )
    return modo or _MODOS[0], elegido


def _visibles(
    unidades: pd.DataFrame, posiciones: pd.DataFrame, modo: str, codigo: str
) -> pd.DataFrame:
    if codigo:
        unidades = unidades[unidades["codigo"] == codigo]
    if modo == _MODOS[2]:
        return unidades
    if posiciones.empty:
        return unidades.head(0)
    utiles = posiciones
    if modo == _MODOS[0]:
        utiles = posiciones[posiciones["revision"] == "sin_revisar"]
    claves = set(zip(utiles["codigo"], utiles["indice"], strict=True))
    return unidades[[(u.codigo, u.indice) in claves for u in unidades.itertuples(index=False)]]


# ══════════════════════════════════════════════════════════════════════════════
#  Una unidad
# ══════════════════════════════════════════════════════════════════════════════


def _unidad(db_path: Path, unidad: Any, posiciones: pd.DataFrame, titulo: str) -> None:
    """Texto numerado a la izquierda; fichas, en el mismo orden, a la derecha."""
    fichas = sorted(
        posiciones.to_dict(orient="records"),
        key=lambda p: [e["tramo"] for e in p["evidencias"]] or [[0, 0]],
    )
    st.markdown("<hr class='ep-divider'>", unsafe_allow_html=True)
    izquierda, derecha = st.columns([1.15, 1], gap="large")
    tramos = []
    for numero, posicion in enumerate(fichas, start=1):
        if posicion["revision"] == "rechazada":
            continue
        tramos += [Tramo(*e["tramo"], "mark", numero) for e in posicion["evidencias"]]
        tramos += [Tramo(*t, "u") for t in posicion["tramos_ancla"]]
    with izquierda:
        st.markdown(
            f"<div class='ep-ficha-datos'>{html.escape(titulo)}</div>"
            f"<div class='ep-ficha-texto'>{marcar(unidad.texto, tramos)}</div>",
            unsafe_allow_html=True,
        )
        with st.expander("Agregar una posición que falta"):
            _agregar(db_path, unidad)
    with derecha:
        if not fichas:
            st.caption("El modelo no encontró valoraciones en esta unidad.")
        for numero, posicion in enumerate(fichas, start=1):
            _ficha(db_path, posicion, numero)


def _repo(db_path: Path) -> RevisionRepository:
    return RevisionRepository(Database(db_path))


def _ficha(db_path: Path, posicion: dict[str, Any], numero: int) -> None:
    lugar = (posicion["codigo"], posicion["indice"], posicion["clave_posicion"])
    # Dos posiciones iguales en todo comparten la decisión, pero no los controles.
    llave = f"rvp_{abs(hash(lugar))}_{numero}"
    estado = posicion["revision"]
    with st.container(border=True):
        tachado = " ep-rechazada" if estado == "rechazada" else ""
        detalle = ""
        if estado == "sin_revisar" and posicion["deteccion"] == "directa":
            detalle = " La encontró un solo camino: mirarla con más cuidado."
        st.markdown(
            f"<div class='ep-ficha-cabeza{tachado}'><sup class='ep-llamada'>{numero}</sup>"
            f"<b class='ep-{posicion['orientacion']}'>{ORIENTACIONES[posicion['orientacion']]}</b> "
            f"{html.escape(posicion['objeto'])}</div>"
            f"<div class='ep-ficha-datos'>Valora: {html.escape(posicion['quien'])}. "
            f"{html.escape(posicion['justificacion'] or '')}</div>"
            f"<div class='ep-ficha-datos'><b>{REVISIONES[estado]}.</b>{detalle}</div>",
            unsafe_allow_html=True,
        )
        if estado == "sin_revisar":
            aceptar, rechazar = st.columns(2)
            aceptar.button(
                "Aceptar",
                key=f"{llave}_si",
                width="stretch",
                on_click=lambda: _repo(db_path).decidir(*lugar, "aceptada"),
            )
            rechazar.button(
                "Rechazar",
                key=f"{llave}_no",
                width="stretch",
                on_click=lambda: _repo(db_path).decidir(*lugar, "rechazada"),
            )
        else:
            st.button(
                "Quitar" if estado == "agregada" else "Deshacer",
                key=f"{llave}_atras",
                on_click=lambda: _repo(db_path).deshacer(*lugar),
            )
        if estado not in ("rechazada", "agregada"):
            with st.expander("Corregir"):
                _corregir(db_path, posicion, lugar, llave)


# ══════════════════════════════════════════════════════════════════════════════
#  Formularios
# ══════════════════════════════════════════════════════════════════════════════


def _campos(llave: str, previa: dict[str, Any]) -> dict[str, Any]:
    """Controles comunes a corregir y agregar."""
    objeto = st.text_input(
        "Qué se valora",
        previa.get("objeto", ""),
        key=f"{llave}_obj",
        placeholder="la reforma laboral",
    )
    una, otra = st.columns(2)
    orientaciones = list(ORIENTACIONES)
    orientacion = una.selectbox(
        "Orientación",
        orientaciones,
        index=orientaciones.index(previa.get("orientacion", orientaciones[0])),
        format_func=ORIENTACIONES.__getitem__,
        key=f"{llave}_ori",
    )
    responsables = list(_RESPONSABLES)
    actual = previa.get("responsable", "enunciador")
    responsable = otra.selectbox(
        "Quién valora",
        responsables,
        index=responsables.index(actual if actual in responsables else "indeterminado"),
        format_func=_RESPONSABLES.__getitem__,
        key=f"{llave}_resp",
    )
    fuente = st.text_input(
        "Nombre de la otra voz",
        previa.get("fuente") or "",
        key=f"{llave}_fte",
        help="Sólo si valora otra voz.",
    )
    justificacion = st.text_input(
        "Por qué", previa.get("justificacion") or "", key=f"{llave}_jus", placeholder="Opcional"
    )
    return {
        "objeto": " ".join(objeto.split()),
        "orientacion": orientacion,
        "responsable": responsable,
        "fuente": " ".join(fuente.split()) or None if responsable == "otro_actor" else None,
        "justificacion": justificacion.strip(),
    }


def _problema(campos: dict[str, Any]) -> str:
    if not campos["objeto"]:
        return "Falta decir qué se valora."
    if campos["responsable"] == "otro_actor" and not campos["fuente"]:
        return "Falta el nombre de la otra voz."
    return ""


def _corregir(
    db_path: Path, posicion: dict[str, Any], lugar: tuple[str, int, str], llave: str
) -> None:
    with st.form(f"{llave}_form", border=False):
        campos = _campos(llave, posicion)
        if not st.form_submit_button("Guardar la corrección", type="primary"):
            return
    if problema := _problema(campos):
        st.error(problema)
        return
    _repo(db_path).decidir(*lugar, "corregida", campos)
    st.rerun()


def _agregar(db_path: Path, unidad: Any) -> None:
    llave = f"rvp_mas_{abs(hash((unidad.codigo, unidad.indice)))}"
    with st.form(f"{llave}_form", border=False, clear_on_submit=False):
        evidencia = st.text_area(
            "Palabras del texto donde se ve",
            key=f"{llave}_evi",
            height=80,
            help="Copialas tal cual: con ellas se marca el lugar.",
        )
        campos = _campos(llave, {})
        if not st.form_submit_button("Agregar", type="primary"):
            return
    lugares = ubicar(unidad.texto, evidencia)
    problema = _problema(campos)
    if not evidencia.strip():
        problema = "Faltan las palabras del texto donde se ve."
    elif not lugares:
        problema = "Esas palabras no están así en el texto. Copialas tal cual."
    if problema:
        st.error(problema)
        return
    inicio, fin = lugares[0]
    anclas = [list(t) for t in ubicar(unidad.texto, campos["objeto"])]
    _repo(db_path).agregar(
        unidad.codigo,
        unidad.indice,
        {
            **campos,
            "evidencias": [{"tramo": [inicio, fin], "texto": unidad.texto[inicio:fin]}],
            "tramos_ancla": anclas[:1],
            "ancla": campos["objeto"] if anclas else None,
        },
    )
    for sufijo in ("evi", "obj", "fte", "jus"):
        st.session_state.pop(f"{llave}_{sufijo}", None)
    st.rerun()
