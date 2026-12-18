# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.components.tab_valoraciones
#
#  Posicionamientos: qué se valora, quién lo hace y con qué emociones coincide.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import html
from pathlib import Path

import pandas as pd
import streamlit as st

from emoparse.analysis import valoraciones as analisis
from emoparse.analysis.valoraciones import ORIENTACIONES, RESPONSABLES
from emoparse.app import data
from emoparse.app.components import _emofilter
from emoparse.app.components._marcas import Tramo, marcar
from emoparse.viz.valoraciones import barras_orientacion, matriz, matriz_posturas, red_posturas

_POR_PAGINA = 10
#: Más allá, la red y la matriz dejan de leerse.
_ACTORES, _OBJETOS = 15, 30
REVISIONES = {
    "sin_revisar": "Sin revisar",
    "aceptada": "Aceptada",
    "corregida": "Corregida",
    "agregada": "Agregada a mano",
    "rechazada": "Rechazada",
}
_DETECCION = {
    "localizada": "Por los dos caminos o por el principal",
    "directa": "Sólo en la lectura libre: revisar primero",
    "agregada": "Agregada a mano",
}


def explicar_que_falta(original: Path) -> None:
    """Cómo sumar valoraciones a una corrida que no las tiene."""
    if not data.get_valoracion_unidades(original).empty:
        st.info("No se encontraron valoraciones en las unidades analizadas.")
        return
    st.info("Esta corrida todavía no tiene valoraciones.")
    st.markdown(
        "Se suman desde la terminal, con Gemma 4 31B. Tarda cerca de un minuto por unidad y, "
        "si se corta, la misma orden continúa donde quedó."
    )
    st.code(f"emoparse valorar --db {original} --binario RUTA_A_LLAMA_SERVER", "bash")
    st.markdown("Si ya analizaste esta corrida con el módulo suelto, se importa sin repetir:")
    st.code(f"emoparse valorar --db {original} --importar CARPETA", "bash")


def cargar(db_path: Path, original: Path) -> pd.DataFrame | None:
    """Posiciones de los textos a la vista, o `None` después de explicar qué falta."""
    unidades = data.get_valoracion_unidades(db_path)
    if unidades.empty:
        explicar_que_falta(original)
        return None
    estados = unidades["estado"].value_counts()
    faltan, fallidas = int(estados.get("pendiente", 0)), int(estados.get("no_analizada", 0))
    if faltan or fallidas:
        partes = [f"sin analizar, {faltan}"] if faltan else []
        partes += [f"con error, {fallidas}"] if fallidas else []
        st.warning(
            f"Unidades analizadas: {int(estados.get('analizada', 0))} de {len(unidades)} "
            f"({'; '.join(partes)}). Lo que no aparece acá puede estar en las que faltan."
        )
    posiciones = data.get_posiciones(db_path)
    if posiciones.empty:
        st.info("No se encontraron valoraciones en las unidades analizadas.")
        return None
    return posiciones


# ══════════════════════════════════════════════════════════════════════════════
#  Qué se valora
# ══════════════════════════════════════════════════════════════════════════════


def render(db_path: Path, original: Path) -> None:
    """Objetos valorados, por orientación, y cada posición con sus palabras."""
    todas = cargar(db_path, original)
    if todas is None:
        return
    vistas = _filtrar(db_path, todas)
    objetos = vistas["objeto_visible"].nunique()
    sin_revisar = int((vistas["revision"] == "sin_revisar").sum())
    st.caption(
        f"Se ven {len(vistas)} de {len(todas)} posiciones, sobre {objetos} "
        f"{'objeto' if objetos == 1 else 'objetos'}. "
        + (f"Sin revisar: {sin_revisar}." if sin_revisar else "Todas están revisadas.")
    )
    if vistas.empty:
        st.info("Ninguna posición cumple esos filtros.")
        return

    por = st.segmented_control(
        "Agrupar por",
        ["Qué se valora", "Quién valora"],
        default="Qué se valora",
        key="val_por",
    )
    columna = "quien" if por == "Quién valora" else "objeto_visible"
    cuantos = st.slider("Cuántos mostrar", 5, 40, 15, 5, key="val_top")
    recuento = analisis.recuento(vistas, columna)
    st.plotly_chart(
        barras_orientacion(recuento.head(cuantos)),
        width="stretch",
        config={
            "displaylogo": False,
            "toImageButtonOptions": {"scale": 3, "filename": "valoraciones"},
        },
    )
    if columna == "objeto_visible":
        st.caption(
            "Se juntan los objetos dichos con las mismas palabras y los que agrupaste en "
            "«Revisar, Objetos»."
        )
    _exportar(vistas)
    _listar(db_path, vistas)


def _filtrar(db_path: Path, todas: pd.DataFrame) -> pd.DataFrame:
    """Filtros propios de las posiciones. Uno vacío no restringe."""
    c1, c2, c3, c4 = st.columns(4)
    presentes = todas["responsable"].map(RESPONSABLES).fillna(analisis.SIN_NOMBRE)
    voces = c1.multiselect(
        "Quién valora", sorted(presentes.unique()), placeholder="Todos", key="val_f_resp"
    )
    nombres = c2.multiselect(
        "Quién, por su nombre",
        sorted(todas["quien"].unique(), key=str.casefold),
        placeholder="Todos",
        key="val_f_quien",
    )
    orientaciones = c3.multiselect(
        "Orientación",
        [o for o in ORIENTACIONES if o in set(todas["orientacion"])],
        format_func=ORIENTACIONES.__getitem__,
        placeholder="Todas",
        key="val_f_orient",
    )
    detecciones = c4.multiselect(
        "Cómo se encontró",
        [d for d in _DETECCION if d in set(todas["deteccion"])],
        format_func=_DETECCION.__getitem__,
        placeholder="Todas",
        key="val_f_det",
    )
    c5, c6, c7 = st.columns([1, 1, 1])
    buscado = c5.text_input(
        "Buscar en el objeto", placeholder="reforma laboral", key="val_f_texto"
    ).strip()
    referentes = data.get_intervinientes(db_path, todas)
    estados = c7.multiselect(
        "Revisión",
        [e for e in REVISIONES if e in set(todas["revision"])],
        format_func=REVISIONES.__getitem__,
        placeholder="Todas",
        key="val_f_rev",
    )
    intervinientes = []
    if referentes:
        intervinientes = c6.multiselect(
            "Quién interviene en el objeto",
            sorted(referentes, key=lambda r: (-len(referentes[r]), r)),
            format_func=lambda r: f"{r.replace('_', ' ')} ({len(referentes[r])})",
            placeholder="Cualquiera",
            key="val_f_ref",
            help="Coincidencia de nombres con los referentes de la corrida. Que alguien intervenga "
            "en el objeto no quiere decir que sea él lo valorado.",
        )
    visibles = todas
    if voces:
        visibles = visibles[presentes.loc[visibles.index].isin(voces)]
    if nombres:
        visibles = visibles[visibles["quien"].isin(nombres)]
    if orientaciones:
        visibles = visibles[visibles["orientacion"].isin(orientaciones)]
    if detecciones:
        visibles = visibles[visibles["deteccion"].isin(detecciones)]
    if estados:
        visibles = visibles[visibles["revision"].isin(estados)]
    if buscado:
        plegado = analisis.plegar(buscado)
        visibles = visibles[
            visibles["objeto"].map(analisis.plegar).str.contains(plegado, regex=False)
        ]
    if intervinientes:
        elegidos = set().union(*(referentes[r] for r in intervinientes))
        visibles = visibles[visibles["objeto"].isin(elegidos)]
    return visibles


def tabla_exportable(posiciones: pd.DataFrame) -> pd.DataFrame:
    """Las posiciones con nombres de columna legibles y la evidencia en una celda."""
    return pd.DataFrame(
        {
            "codigo": posiciones["codigo"],
            "unidad": posiciones["indice"],
            "frases": posiciones["frases"].map(lambda f: ", ".join(map(str, f))),
            "quien_valora": posiciones["quien"],
            "responsable": posiciones["responsable"],
            "objeto": posiciones["objeto"],
            "grupo": posiciones["grupo"],
            "orientacion": posiciones["orientacion"],
            "justificacion": posiciones["justificacion"],
            "evidencia": posiciones["evidencias"].map(
                lambda e: " […] ".join(x["texto"] for x in e)
            ),
            "palabras_del_objeto": posiciones["ancla"],
            "deteccion": posiciones["deteccion"],
            "revision": posiciones["revision"],
            "texto": posiciones["texto"],
        }
    )


def _exportar(posiciones: pd.DataFrame) -> None:
    _, boton = st.columns([3.4, 1])
    boton.download_button(
        "Exportar tabla",
        lambda: tabla_exportable(posiciones).to_csv(index=False).encode("utf-8-sig"),
        "valoraciones.csv",
        "text/csv",
        width="stretch",
        on_click="ignore",
        key="val_csv",
    )


def _listar(db_path: Path, posiciones: pd.DataFrame) -> None:
    """Cada posición con su texto, la evidencia resaltada y el objeto subrayado."""
    st.markdown("### En sus palabras")
    paginas = (len(posiciones) - 1) // _POR_PAGINA + 1
    pagina = 1
    if paginas > 1:
        pagina = int(st.number_input(f"Página, de {paginas}", 1, paginas, 1, key="val_pagina"))
    titulos = data.codigo_labels(db_path)
    visibles = posiciones.iloc[(pagina - 1) * _POR_PAGINA : pagina * _POR_PAGINA]
    st.markdown(
        "".join(
            _ficha(p, titulos.get(p.codigo, p.codigo)) for p in visibles.itertuples(index=False)
        ),
        unsafe_allow_html=True,
    )


def _tramos(posicion: object) -> list[Tramo]:
    return [Tramo(*e["tramo"]) for e in posicion.evidencias] + [
        Tramo(*t, "u") for t in posicion.tramos_ancla
    ]


def _ficha(posicion: object, titulo: str) -> str:
    quien = html.escape(str(posicion.quien))
    if posicion.responsable != "enunciador":
        quien += f" ({RESPONSABLES.get(posicion.responsable, '').lower()})"
    return (
        "<div class='ep-ficha'>"
        f"<div class='ep-ficha-cabeza'><b class='ep-{posicion.orientacion}'>"
        f"{ORIENTACIONES[posicion.orientacion]}</b> {html.escape(posicion.objeto)}</div>"
        f"<div class='ep-ficha-datos'>Valora: {quien}. {html.escape(titulo)}</div>"
        f"<div class='ep-ficha-texto'>{marcar(posicion.texto, _tramos(posicion))}"
        "</div>"
        f"<div class='ep-ficha-datos'>{html.escape(str(posicion.justificacion or ''))}</div></div>"
    )


# ══════════════════════════════════════════════════════════════════════════════
#  Emoción y posición
# ══════════════════════════════════════════════════════════════════════════════


def render_emocion(db_path: Path, original: Path) -> None:
    """Qué emociones aparecen en las frases donde se valora a favor o en contra."""
    posiciones = cargar(db_path, original)
    if posiciones is None:
        return
    emociones = data.get_emociones_filtrables(db_path)
    if emociones.empty:
        st.info("No hay emociones en estos textos para cruzar.")
        return
    emociones = _emofilter.filter_panel(emociones, key="val_emo").copy()
    emociones["emocion"] = emociones["tipo_emocion_canonico"].where(
        emociones["tipo_emocion_canonico"].fillna("").astype(str).str.strip() != "",
        emociones["tipo_emocion"],
    )
    mismo = st.toggle(
        "Sólo si siente quien valora",
        key="val_mismo",
        help="Deja afuera, por ejemplo, el miedo de los jubilados en una frase donde quien "
        "enuncia critica al gobierno.",
    )
    pares = analisis.cruzar(posiciones, emociones, mismo_actor=mismo)
    if pares.empty:
        st.info("Ninguna frase reúne una emoción y una posición con esos filtros.")
        return
    tabla = analisis.tabla_cruzada(pares)
    st.plotly_chart(matriz(tabla), width="stretch", config={"displaylogo": False})
    st.caption(
        "Cada celda cuenta las frases donde aparecen las dos cosas. Compartir la frase no quiere "
        "decir que la emoción se dirija a ese objeto: conviene leer los textos."
    )
    izquierda, derecha = st.columns(2)
    emocion = izquierda.selectbox("Emoción", list(tabla.index), key="val_emo_sel")
    orientacion = derecha.selectbox(
        "Orientación", list(tabla.columns), format_func=ORIENTACIONES.__getitem__, key="val_ori_sel"
    )
    elegidos = pares[(pares["emocion"] == emocion) & (pares["orientacion"] == orientacion)]
    if elegidos.empty:
        st.caption("Ninguna frase reúne esas dos.")
        return
    st.dataframe(
        elegidos.drop_duplicates(["codigo", "frase_idx", "emocion_idx", "objeto"])[
            ["frase", "experienciador_efectivo", "fuente_efectiva", "quien", "objeto"]
        ].rename(
            columns={
                "frase": "Texto",
                "experienciador_efectivo": "Siente",
                "fuente_efectiva": "Ante",
                "quien": "Valora",
                "objeto": "Objeto valorado",
            }
        ),
        width="stretch",
        hide_index=True,
    )


# ══════════════════════════════════════════════════════════════════════════════
#  Coincidencias y conflictos
# ══════════════════════════════════════════════════════════════════════════════


def render_coincidencias(db_path: Path, original: Path) -> None:
    """Actores que valoran los mismos objetos, igual o al revés."""
    posiciones = cargar(db_path, original)
    if posiciones is None:
        return
    posiciones = _preparar(db_path, original, posiciones)
    tabla = analisis.posturas(posiciones)
    if tabla.empty:
        st.info("Ningún objeto es valorado a favor o en contra por dos actores o más.")
        st.markdown(
            "Suele pasar cuando cada uno nombra el objeto a su manera. En «Revisar, Objetos» se "
            "juntan los que nombran lo mismo."
        )
        return
    todos = len(tabla.columns)
    cuantos = todos
    if todos > _ACTORES:
        cuantos = st.slider(
            f"Actores que se muestran, de {todos}",
            5,
            min(todos, 4 * _ACTORES),
            _ACTORES,
            key="coi_actores",
            help="Entran primero los que comparten más objetos con otros.",
        )
    tabla = analisis.principales(tabla, actores=cuantos)
    pares = analisis.vinculos(tabla)
    coinciden = int(pares["coinciden"].map(bool).sum())
    chocan = int(pares["se_enfrentan"].map(bool).sum())
    st.caption(
        f"Actores: {len(tabla.columns)}. Objetos que comparten: {len(tabla)}. "
        f"Pares que coinciden en algo: {coinciden}. Pares que se enfrentan en algo: {chocan}."
    )
    if len(tabla.columns) > 2 and not pares.empty:
        try:
            st.plotly_chart(red_posturas(pares), width="stretch", config={"displaylogo": False})
        except ImportError:
            st.info('El dibujo de la red necesita: pip install -e ".[network]"')
    st.markdown("### Quién está a favor y quién en contra")
    visible = analisis.principales(tabla, actores=cuantos, objetos=_OBJETOS)
    st.plotly_chart(matriz_posturas(visible), width="stretch", config={"displaylogo": False})
    if len(visible.columns) > 8:
        st.caption("Azul, a favor; naranja, en contra; violeta, dividido.")
    if len(visible) < len(tabla):
        st.caption(
            f"Se ven los {len(visible)} objetos que más actores valoran, de {len(tabla)}. "
            "Los vínculos cuentan todos."
        )
    st.caption(
        "Si alguien valora el mismo objeto de las dos maneras, cuenta la más frecuente; si "
        "empatan, figura como dividido y no suma ni coincidencia ni enfrentamiento."
    )
    if not pares.empty:
        _leer_par(posiciones, pares)


def _preparar(db_path: Path, original: Path, posiciones: pd.DataFrame) -> pd.DataFrame:
    """Qué posiciones cuentan y si se aprovechan las agrupaciones sin confirmar."""
    from emoparse.app.components.tab_objetos import sugeridas

    izquierda, derecha = st.columns(2)
    revisadas = posiciones[posiciones["revision"] != "sin_revisar"]
    sin_revisar = len(posiciones) - len(revisadas)
    if sin_revisar and not revisadas.empty:
        if not izquierda.toggle(
            f"Incluir las {sin_revisar} posiciones sin revisar", value=True, key="coi_todas"
        ):
            posiciones = revisadas
            sin_revisar = 0
    propuestas = sugeridas(db_path, posiciones)
    if propuestas and derecha.toggle(
        "Juntar también los objetos sugeridos",
        key="coi_sug",
        help="Usa las agrupaciones propuestas en «Revisar, Objetos» sin confirmarlas.",
    ):
        nombres = {c: p.nombre for p in propuestas for c in p.claves}
        posiciones = posiciones.assign(
            objeto_visible=[
                nombres.get(c, v)
                for c, v in zip(posiciones["clave"], posiciones["objeto_visible"], strict=True)
            ]
        )
    if sin_revisar:
        st.warning(
            f"Hay {sin_revisar} posiciones sin revisar: un vínculo puede apoyarse en un error "
            "del modelo. Conviene leer los textos antes de concluir."
        )
    return posiciones


def _leer_par(posiciones: pd.DataFrame, pares: pd.DataFrame) -> None:
    """Los textos que sostienen el vínculo entre dos actores."""
    st.markdown("### Leer un vínculo")
    elegido = st.selectbox(
        "Par",
        list(pares.index),
        format_func=lambda i: (
            f"{pares.at[i, 'uno']} y {pares.at[i, 'otro']}: "
            f"coinciden en {len(pares.at[i, 'coinciden'])}, "
            f"se enfrentan en {len(pares.at[i, 'se_enfrentan'])}"
        ),
        key="coi_par",
    )
    par = pares.loc[elegido]
    for etiqueta, objetos in (
        ("Coinciden", par["coinciden"]),
        ("Se enfrentan", par["se_enfrentan"]),
    ):
        for objeto in objetos:
            st.markdown(f"##### {etiqueta}: {html.escape(objeto)}")
            propias = posiciones[
                (posiciones["objeto_visible"] == objeto)
                & posiciones["quien"].isin([par["uno"], par["otro"]])
                & posiciones["orientacion"].isin(["favorable", "desfavorable"])
            ]
            st.markdown(
                "".join(_ficha(p, "") for p in propias.itertuples(index=False)),
                unsafe_allow_html=True,
            )
