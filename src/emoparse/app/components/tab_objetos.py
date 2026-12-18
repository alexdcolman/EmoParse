# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.components.tab_objetos
#
#  Agrupa los objetos que nombran lo mismo con otras palabras y fija quiénes
#  intervienen en cada grupo. Las sugerencias no cambian nada hasta aceptarlas.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import html
from pathlib import Path

import pandas as pd
import streamlit as st

from emoparse.analysis import objetos as analisis
from emoparse.analysis.valoraciones import intervienen
from emoparse.app import data
from emoparse.app.components.tab_valoraciones import explicar_que_falta
from emoparse.storage.db import Database
from emoparse.storage.valoraciones import RevisionRepository

_MOSTRADAS = 10


def objetos_de(posiciones: pd.DataFrame) -> list[analisis.Objeto]:
    """Objetos distintos de la corrida, con el lugar del texto donde se apoyan."""
    return analisis.reunir(
        zip(
            posiciones["codigo"],
            posiciones["indice"],
            posiciones["objeto"],
            posiciones["tramos_ancla"],
            strict=True,
        )
    )


def sugeridas(db_path: Path, posiciones: pd.DataFrame) -> list[analisis.Sugerencia]:
    """Sugerencias que todavía dicen algo nuevo respecto de los grupos hechos."""
    grupos, _, descartes = data.get_objetos_decididos(db_path)
    return [
        s
        for s in analisis.sugerir(objetos_de(posiciones), descartes)
        if len({grupos.get(c, c) for c in s.claves}) > 1
    ]


def render(db_path: Path) -> None:
    """Sugerencias, agrupación a mano y grupos hechos."""
    posiciones = data.get_posiciones(db_path)
    if posiciones.empty:
        explicar_que_falta(db_path)
        return
    grupos, referentes, _ = data.get_objetos_decididos(db_path)
    formas = posiciones.groupby("clave")["objeto"].agg(lambda s: s.value_counts().index[0])
    cuantas = posiciones["clave"].value_counts()

    def nombre(clave: str) -> str:
        veces = int(cuantas.get(clave, 0))
        en = f", en «{grupos[clave]}»" if clave in grupos else ""
        return f"{formas.get(clave, clave)} ({veces}{en})"

    st.caption(
        f"Objetos dichos con palabras distintas: {len(formas)}. Grupos hechos: "
        f"{len(set(grupos.values()))}. El número entre paréntesis es la cantidad de posiciones."
    )
    _sugerencias(db_path, posiciones, nombre)
    st.markdown("### Agrupar a mano")
    _a_mano(db_path, list(formas.index), set(grupos.values()), nombre)
    if grupos:
        st.markdown("### Grupos hechos")
        _hechos(db_path, posiciones, grupos, referentes, nombre)


def _repo(db_path: Path) -> RevisionRepository:
    return RevisionRepository(Database(db_path))


def _sugerencias(db_path: Path, posiciones: pd.DataFrame, nombre) -> None:
    propuestas = sugeridas(db_path, posiciones)
    st.markdown("### Podrían ser lo mismo")
    if not propuestas:
        st.caption("No hay sugerencias pendientes.")
        return
    st.caption(
        "Comparten la palabra central y el lugar del texto o la mitad de las demás palabras. "
        "Medido en 60 textos reales, 9 de cada 10 pares propuestos eran correctos, pero la regla "
        "encuentra menos de la mitad de los que hay: para el resto está la agrupación a mano."
    )
    for propuesta in propuestas[:_MOSTRADAS]:
        llave = f"obj_{abs(hash(propuesta.claves))}"
        with st.container(border=True):
            elegidas = st.multiselect(
                "Objetos",
                list(propuesta.claves),
                default=list(propuesta.claves),
                format_func=nombre,
                key=f"{llave}_m",
                label_visibility="collapsed",
            )
            campo, juntar, separar = st.columns([2.2, 1, 1.2], vertical_alignment="bottom")
            titulo = campo.text_input("Nombre del grupo", propuesta.nombre, key=f"{llave}_n")
            if juntar.button(
                "Juntar",
                key=f"{llave}_si",
                type="primary",
                width="stretch",
                disabled=len(elegidas) < 2 or not titulo.strip(),
            ):
                repo = _repo(db_path)
                repo.juntar(elegidas, titulo)
                # Los que se dejaron afuera no vuelven a proponerse con estos.
                for afuera in set(propuesta.claves) - set(elegidas):
                    for adentro in elegidas:
                        repo.separar([afuera, adentro])
                st.rerun()
            if separar.button("No son lo mismo", key=f"{llave}_no", width="stretch"):
                _repo(db_path).separar(propuesta.claves)
                st.rerun()
    if len(propuestas) > _MOSTRADAS:
        st.caption(f"Quedan {len(propuestas) - _MOSTRADAS} sugerencias más.")


def _a_mano(db_path: Path, claves: list[str], hechos: set[str], nombre) -> None:
    elegidas = st.multiselect(
        "Objetos",
        sorted(claves),
        format_func=nombre,
        placeholder="Escribí una palabra para buscar",
        key="obj_mano",
    )
    campo, boton = st.columns([3.2, 1], vertical_alignment="bottom")
    titulo = campo.selectbox(
        "Grupo",
        sorted(hechos),
        index=None,
        placeholder="Elegí uno o escribí un nombre nuevo",
        accept_new_options=True,
        key="obj_mano_nombre",
    )

    def juntar() -> None:
        _repo(db_path).juntar(elegidas, titulo)
        st.session_state["obj_mano"] = []

    boton.button(
        "Juntar",
        key="obj_mano_si",
        width="stretch",
        disabled=not elegidas or not (titulo or "").strip(),
        on_click=juntar,
    )


def _hechos(
    db_path: Path,
    posiciones: pd.DataFrame,
    grupos: dict[str, str],
    referentes: dict[str, list[str]],
    nombre,
) -> None:
    """Un grupo por panel: miembros, nombre y quiénes intervienen."""
    miembros: dict[str, list[str]] = {}
    for clave, grupo in sorted(grupos.items()):
        miembros.setdefault(grupo, []).append(clave)
    canonicos = data.list_canonicos(db_path)
    for grupo in sorted(miembros, key=str.casefold):
        propias = posiciones[posiciones["clave"].isin(miembros[grupo])]
        llave = f"obj_g_{abs(hash(grupo))}"
        with st.expander(f"{grupo} (objetos: {len(miembros[grupo])}, posiciones: {len(propias)})"):
            quedan = st.multiselect(
                "Objetos del grupo",
                miembros[grupo],
                default=miembros[grupo],
                format_func=lambda c: nombre(c).split(", en «")[0].rstrip(")") + ")",
                key=f"{llave}_m_{len(miembros[grupo])}",
            )
            nuevo = st.text_input("Nombre", grupo, key=f"{llave}_n")
            propuestos = sorted(intervienen(propias["objeto"], canonicos))
            confirmados = referentes.get(grupo)
            quienes = st.multiselect(
                "Quiénes intervienen",
                sorted({*canonicos, *(confirmados or [])}),
                default=propuestos if confirmados is None else confirmados,
                format_func=lambda r: r.replace("_", " "),
                placeholder="Nadie",
                key=f"{llave}_r",
                help="Que alguien intervenga no quiere decir que sea él lo valorado.",
            )
            if confirmados is None and propuestos:
                st.caption("Propuestos por coincidencia de nombres: se confirman al guardar.")
            guardar, deshacer = st.columns(2)
            if guardar.button("Guardar cambios", key=f"{llave}_ok", width="stretch"):
                repo = _repo(db_path)
                repo.soltar(set(miembros[grupo]) - set(quedan))
                if quedan and nuevo.strip():
                    repo.intervienen(grupo, quienes)
                    repo.renombrar(grupo, nuevo)
                st.rerun()
            if deshacer.button("Deshacer el grupo", key=f"{llave}_no", width="stretch"):
                _repo(db_path).soltar(miembros[grupo])
                st.rerun()
            for texto in dict.fromkeys(propias["texto"]):
                st.markdown(
                    f"<div class='ep-ficha-texto'>{html.escape(texto[:400])}"
                    f"{'…' if len(texto) > 400 else ''}</div>",
                    unsafe_allow_html=True,
                )
