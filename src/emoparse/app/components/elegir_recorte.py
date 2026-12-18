# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.components.elegir_recorte
#
#  Diálogo para elegir, guardar y recuperar recortes del corpus.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

from datetime import date
from pathlib import Path

import streamlit as st

from emoparse.app import data, recortes
from emoparse.app.recortes import Indice, Recorte

#: Orden en que se ofrecen las maneras de elegir; el resto va a continuación.
_ORDEN = ("documentos", "hilos", "hashtags", "cuentas", "tipo_discurso")


def _clave(db_path: Path) -> str:
    return f"ep_recorte::{db_path}"


def actual(db_path: Path) -> Recorte:
    """Recorte en uso para esta corrida; vacío si se mira todo el corpus."""
    recorte = st.session_state.get(_clave(db_path))
    return recorte if isinstance(recorte, Recorte) else Recorte()


def usar(db_path: Path, recorte: Recorte) -> None:
    st.session_state[_clave(db_path)] = recorte


def _fecha(valor: str) -> date | None:
    try:
        return date.fromisoformat(valor)
    except ValueError:
        return None


@st.dialog("Elegir recorte", width="large")
def abrir(db_path: Path, indice: Indice) -> None:
    """Muestra los criterios disponibles y cuántos textos quedan."""
    try:
        guardados = recortes.guardados(db_path)
    except ValueError as error:
        st.error(str(error))
        guardados = {}
    base = actual(db_path)
    if guardados:
        nombres = ["", *guardados]
        elegido = st.selectbox(
            "Recortes guardados",
            nombres,
            index=nombres.index(base.nombre) if base.nombre in guardados else 0,
            format_func=lambda n: n or "Ninguno: elegir a mano",
            key="rec_guardado",
        )
        base = guardados[elegido] if elegido else (Recorte() if base.nombre else base)
    # Cada recorte de partida tiene controles propios: al cambiarlo, se recargan.
    marca = base.nombre or "manual"

    st.caption(
        "Dentro de un criterio alcanza con un valor. Si usás varios criterios, "
        "quedan los textos que cumplen todos."
    )
    claves = [c for c in _ORDEN if c in indice.facetas]
    claves += [c for c in indice.facetas if c not in claves]
    criterios: dict[str, tuple[str, ...]] = {}
    for inicio in range(0, len(claves), 2):
        for lugar, clave in zip(st.columns(2), claves[inicio : inicio + 2], strict=False):
            faceta = indice.facetas[clave]
            elegidos = lugar.multiselect(
                faceta.etiqueta,
                list(faceta.textos),
                default=[v for v in base.criterios.get(clave, ()) if v in faceta.textos],
                format_func=faceta.nombre,
                placeholder="Todos",
                key=f"rec_{marca}_{clave}",
            )
            if elegidos:
                criterios[clave] = tuple(elegidos)

    desde = hasta = ""
    dias = sorted(d for d in indice.fechas.values() if d)
    if len(set(dias)) > 1:
        primero, ultimo = date.fromisoformat(dias[0]), date.fromisoformat(dias[-1])
        izquierda, derecha = st.columns(2)
        valores = []
        for lugar, etiqueta, previo in (
            (izquierda, "Desde", base.desde),
            (derecha, "Hasta", base.hasta),
        ):
            valores.append(
                lugar.date_input(
                    etiqueta,
                    value=_fecha(previo),
                    min_value=min(primero, _fecha(previo) or primero),
                    max_value=max(ultimo, _fecha(previo) or ultimo),
                    format="DD/MM/YYYY",
                    key=f"rec_{marca}_{etiqueta}",
                )
            )
        desde, hasta = (v.isoformat() if isinstance(v, date) else "" for v in valores)

    nuevo = Recorte("", criterios, desde, hasta)
    codigos = recortes.resolver(indice, nuevo)
    st.markdown(f"**{len(codigos)}** de {len(indice.codigos)} textos.")
    if (desde or hasta) and len(dias) < len(indice.codigos):
        st.caption(
            f"{len(indice.codigos) - len(dias)} textos no tienen fecha y quedan afuera "
            "al limitar el período."
        )

    nombre = st.text_input(
        "Nombre, para volver a usarlo (opcional)", value=base.nombre, key=f"rec_{marca}_nombre"
    ).strip()
    usar_este, todo, quitar = st.columns([1.2, 1.2, 1])
    if usar_este.button(
        "Usar este recorte", type="primary", disabled=not codigos, width="stretch", key="rec_usar"
    ):
        if nombre and not nuevo.vacio:
            nuevo = Recorte(nombre, criterios, desde, hasta)
            try:
                recortes.guardar(db_path, nuevo)
            except (OSError, ValueError) as error:
                st.error(f"No se pudo guardar: {error}")
                return
        usar(db_path, nuevo)
        st.rerun()
    if todo.button("Usar todo el corpus", width="stretch", key="rec_todo"):
        usar(db_path, Recorte())
        st.rerun()
    if base.nombre in guardados and quitar.button("Borrar", width="stretch", key="rec_borrar"):
        try:
            recortes.borrar(db_path, base.nombre)
        except (OSError, ValueError) as error:
            st.error(f"No se pudo borrar: {error}")
            return
        if actual(db_path).nombre == base.nombre:
            usar(db_path, Recorte())
        st.rerun()


# ══════════════════════════════════════════════════════════════════════════════
#  Tipo de discurso
# ══════════════════════════════════════════════════════════════════════════════

#: Lo elegido, que se conserva al pasar de una página a otra de la sección.
_TIPOS = "ep_tipos_de_discurso"


def por_tipo_de_discurso(db_path: Path) -> Path:
    """Filtro de una sección. Devuelve la corrida, o una copia con los tipos elegidos."""
    tipos = data.get_tipos_de_discurso(db_path)
    presentes = sorted(set(tipos.values()))
    if len(presentes) < 2:
        return db_path
    clave = f"{_TIPOS}_campo"
    previos = [t for t in st.session_state.get(_TIPOS, []) if t in presentes]
    st.session_state[clave] = previos

    def guardar() -> None:
        st.session_state[_TIPOS] = list(st.session_state[clave])

    elegidos = st.multiselect(
        "Tipo de discurso",
        presentes,
        format_func=lambda t: t.replace("_", " ").capitalize(),
        placeholder="Todos",
        key=clave,
        on_change=guardar,
    )
    if not elegidos:
        return db_path
    codigos = tuple(c for c, tipo in tipos.items() if tipo in elegidos)
    return recortes.materializar(db_path, codigos)
