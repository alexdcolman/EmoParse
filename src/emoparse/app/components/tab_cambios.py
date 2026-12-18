# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.components.tab_cambios
#
#  Antes y después: qué cambió al rehacer una etapa y si conviene. Quien mira
#  decide unidad por unidad; las decisiones quedan junto a la corrida nueva.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import glob
import html
import json
import os
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st

from emoparse.analysis import cambios, graficos, hechos
from emoparse.app import data, etapas, rehacer
from emoparse.app.components._posts import exportar
from emoparse.app.components.tab_prompts import comparar as comparar_textos
from emoparse.app.components.tab_prompts import diferencias
from emoparse.app.revision_overlay import (
    OverlayCorruptError,
    RevisionOverlay,
    default_overlay_path,
)
from emoparse.viz import informes as figuras

_DECISIONES = {"mejora": "Mejora", "empeora": "Empeora", "igual": "Da lo mismo"}
_POR_PAGINA = 10


def render(db_path: Path, runs_dir: Path) -> None:
    """La corrida abierta contra aquella de la que salió."""
    dato = rehacer.procedencia(db_path)
    if dato is None:
        _ofrecer(db_path, runs_dir)
        return
    antes = rehacer.ruta_de_origen(db_path, dato)
    if antes is None:
        st.info(f"No se encuentra la corrida de origen, {dato['origen']}.sqlite.")
        return
    etapa = dato["etapa"]
    _encabezado(db_path, dato, antes)
    posibles = [e for e in dato["ejecutadas"] if e in etapas.ETAPAS]
    if len(posibles) > 1:
        etapa = (
            st.segmented_control(
                "Etapa",
                posibles,
                default=etapa,
                format_func=etapas.nombre,
                key="cam_etapa",
                label_visibility="collapsed",
            )
            or etapa
        )
    comparacion = cambios.comparar(antes, db_path, etapa, dato["pedidos"])
    _estado(db_path, etapa)
    if dato["version"]:
        _control(comparacion, db_path, dato, antes, etapa)
    if not comparacion.pares:
        st.info("Ninguna de las dos corridas tiene resultados de esta etapa en estos textos.")
        return
    _resumen(comparacion, antes, etapa)
    if etapa in ("emotions", "characterizer"):
        _figura(antes, db_path, dato["pedidos"], etapa)
    _unidad_por_unidad(comparacion, db_path, etapa)


def _textos(n: int) -> str:
    return "1 texto" if n == 1 else f"{n} textos"


def _ofrecer(db_path: Path, runs_dir: Path) -> None:
    """Si no es una corrida rehecha, nombra las que salieron de ella."""
    propias = []
    for corrida in data.list_runs(runs_dir):
        dato = rehacer.procedencia(corrida.path)
        if dato and dato["origen"] == db_path.stem:
            propias.append(
                {
                    "Corrida": corrida.name,
                    "Etapa": etapas.nombre(dato["etapa"]),
                    "Versión": dato["version"] or "sin cambios",
                    "Para qué": dato["nota"],
                    "Textos": len(dato["pedidos"]),
                    "Hecha": str(dato["creada"])[:16].replace("T", " "),
                }
            )
    if not propias:
        st.info(
            "Esta página compara una corrida rehecha con la de origen. Se arma en «Edición», que "
            "deja la orden para la terminal."
        )
        return
    st.markdown("Corridas hechas a partir de ésta. Para ver qué cambió, abrila en «Corrida».")
    st.dataframe(pd.DataFrame(propias), width="stretch", hide_index=True)


def _encabezado(db_path: Path, dato: dict[str, Any], antes: Path) -> None:
    con = f"con la versión **{html.escape(dato['version'])}**" if dato["version"] else "sin cambios"
    st.markdown(
        f"**{etapas.nombre(dato['etapa'])}**, {con}, en {_textos(len(dato['pedidos']))} de "
        f"**{html.escape(dato['origen'])}**."
        + (f" Para qué: {html.escape(dato['nota'])}." if dato["nota"] else "")
    )
    if not dato["version"]:
        st.caption("Es un control: todo lo que cambió acá es variación propia del modelo.")
        return
    tabla = comparar_textos(
        *(
            r[r["stage"] == dato["etapa"]] if not r.empty else r
            for r in (data.get_recursos(db_path), data.get_recursos(antes))
        )
    )
    distintos = tabla[tabla["estado"] == "cambia"] if not tabla.empty else tabla
    if not distintos.empty:
        with st.expander("Qué se cambió en los textos"):
            for fila in distintos.to_dict(orient="records"):
                st.markdown(f"**{html.escape(fila['nombre'])}**")
                st.markdown(diferencias(fila["otra"], fila["esta"]), unsafe_allow_html=True)


def _control(
    comparacion: cambios.Comparacion, db_path: Path, dato: dict[str, Any], antes: Path, etapa: str
) -> None:
    """Cuánto cambia el mismo análisis sin tocar nada: sin eso no se sabe qué hizo la versión."""
    pedido = rehacer.Pedido(antes, dato["etapa"])
    for ruta in sorted(db_path.parent.glob(f"{glob.escape(pedido.sugerido())}*.sqlite")):
        control = rehacer.procedencia(ruta)
        if control is None or etapa not in control["ejecutadas"]:
            continue
        comunes = set(control["pedidos"]) & set(dato["pedidos"])
        if not comunes:
            continue
        suya = cambios.comparar(antes, ruta, etapa, comunes)
        if not suya.pares:
            continue
        st.markdown(
            f"Rehecha sin cambios, varió el **{100 * suya.parte_cambiada:.0f} %** de los "
            f"resultados; con esta versión, el **{100 * comparacion.parte_cambiada:.0f} %**. "
            "La diferencia entre los dos es lo que se puede atribuir a la edición."
        )
        return
    config = rehacer.leer_origen(db_path).config
    modelo = config.models.get(config.pipeline.stages.get(etapa, "")) if config else None
    if modelo is not None and modelo.temperature > 0:
        st.caption(
            f"El modelo usa temperatura {modelo.temperature:g}: una parte de los cambios puede ser "
            "variación propia. Para saber cuánta, en «Edición» rehacé los mismos textos sin "
            "ninguna versión."
        )


def _estado(db_path: Path, etapa: str) -> None:
    for s in data.get_stage_statuses(db_path):
        if s.stage == etapa and (s.pending or s.failed):
            st.warning(
                f"Faltan {s.pending + s.failed} {s.unidad}"
                + (f", {s.failed} con error" if s.failed else "")
                + ". La misma orden vuelve a probar sólo lo que falta."
            )


# ══════════════════════════════════════════════════════════════════════════════
#  Resumen
# ══════════════════════════════════════════════════════════════════════════════


def _resumen(comparacion: cambios.Comparacion, antes: Path, etapa: str) -> None:
    hay = comparacion.cambios
    cuentas = {t: sum(c.tipo == t for c in hay) for t in ("cambia", "aparece", "desaparece")}
    partes = [
        f"**{n}** {singular if n == 1 else plural}"
        for n, singular, plural in (
            (comparacion.iguales, "queda igual", "quedan iguales"),
            (cuentas["cambia"], "cambia", "cambian"),
            (cuentas["aparece"], "aparece", "aparecen"),
            (cuentas["desaparece"], "desaparece", "desaparecen"),
        )
        if n
    ]
    st.markdown("De los resultados de esta etapa, " + ", ".join(partes) + ".")
    if pasajes := [p for p in comparacion.pasajes() if p[3] > 1]:
        lineas = [
            f"- {_campo(c)}: de *{html.escape(_legible(a) or 'vacío')}* a "
            f"*{html.escape(_legible(b) or 'vacío')}* ({n})"
            for c, a, b, n in pasajes[:6]
        ]
        st.markdown("Los cambios más repetidos:\n\n" + "\n".join(lineas))
    if etapa in ("emotions", "characterizer"):
        _contra_correcciones(comparacion, antes, etapa)


def _contra_correcciones(comparacion: cambios.Comparacion, antes: Path, etapa: str) -> None:
    """Lo que ya se corrigió a mano es la mejor medida de si la versión nueva conviene."""
    try:
        revision = RevisionOverlay(default_overlay_path(antes))
    except OverlayCorruptError:
        return
    resueltas, total = cambios.contra_correcciones(
        comparacion,
        revision.iter_emocion_overrides(),
        # Sólo la detección puede dejar de ver una emoción.
        set(revision.iter_borradas()) if etapa == "emotions" else (),
    )
    if total:
        st.markdown(
            f"De las **{total}** correcciones que hiciste en estos textos, la versión nueva ya da "
            f"**{resueltas}** sin ayuda."
        )


def _figura(antes: Path, despues: Path, pedidos: list[str], etapa: str) -> None:
    """El mismo gráfico de la comparación entre grupos, con los dos momentos."""
    tablas = []
    unidades = {(c, u) for c, u, _ in data.iter_all_frases(despues)}
    for momento, ruta in (("Antes", antes), ("Después", despues)):
        tabla = data.get_emociones_filtrables(ruta)
        if tabla.empty:
            return
        presentes = [p in unidades for p in zip(tabla["codigo"], tabla["frase_idx"], strict=True)]
        propia = tabla[presentes]
        propia = propia[propia["codigo"].isin(pedidos)]
        tablas.append(propia.assign(codigo=momento + ":" + propia["codigo"].astype(str)))
    juntas = hechos.preparar(pd.concat(tablas, ignore_index=True))
    grupos = [(m, [c for c in juntas["codigo"].unique() if c.startswith(m)]) for m in _MOMENTOS]
    try:
        if etapa == "characterizer":
            figura = figuras.forias_frente(graficos.de_forias_frente(*grupos, juntas)[0])
        else:
            figura = figuras.emociones_frente(
                graficos.de_emociones_frente(*grupos, juntas)[0], _MOMENTOS
            )
    except graficos.NoAlcanza:
        return
    st.plotly_chart(figura, width="stretch", config={"displaylogo": False}, key="cam_figura")


_MOMENTOS = ("Antes", "Después")


# ══════════════════════════════════════════════════════════════════════════════
#  Unidad por unidad
# ══════════════════════════════════════════════════════════════════════════════


def _archivo(db_path: Path) -> Path:
    return db_path.parent / db_path.stem / "antes_despues.json"


def _leer(db_path: Path) -> dict[str, str]:
    try:
        contenido = json.loads(_archivo(db_path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return {str(k): str(v) for k, v in contenido.items()} if isinstance(contenido, dict) else {}


def _anotar(db_path: Path, clave: str, llave: str) -> None:
    decisiones = _leer(db_path)
    if elegida := st.session_state.get(llave):
        decisiones[clave] = elegida
    else:
        decisiones.pop(clave, None)
    ruta = _archivo(db_path)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    provisorio = ruta.with_suffix(".tmp")
    provisorio.write_text(json.dumps(decisiones, ensure_ascii=False, indent=2) + "\n", "utf-8")
    os.replace(provisorio, ruta)


def _unidad_por_unidad(comparacion: cambios.Comparacion, db_path: Path, etapa: str) -> None:
    lugares = comparacion.lugares()
    if not lugares:
        st.success("No cambió ningún resultado.")
        return
    st.markdown("### Unidad por unidad")
    decisiones = {
        lugar: decision
        for lugar in lugares
        if (decision := _leer(db_path).get(_clave(etapa, lugar)))
    }
    conteo = {d: sum(v == d for v in decisiones.values()) for d in _DECISIONES}
    texto, boton = st.columns([3, 1], vertical_alignment="center")
    if decisiones:
        texto.markdown(
            f"Decidiste {len(decisiones)} de {len(lugares)}: "
            + ", ".join(f"**{conteo[d]}** {n.lower()}" for d, n in _DECISIONES.items() if conteo[d])
            + "."
        )
    else:
        texto.caption(f"{len(lugares)} unidades con cambios. Marcá si cada una mejora o empeora.")
    tabla = comparacion.tabla()
    tabla.insert(2, "decision", [decisiones.get(p, "") for p in _lugares_de(tabla)])
    with boton:
        exportar(
            tabla, f"{db_path.stem}_cambios.csv", "cam_csv", "Exportar cambios", ancho="stretch"
        )
    pendientes = st.toggle("Sólo las que faltan decidir", key="cam_faltan")
    visibles = [x for x in lugares if not (pendientes and x in decisiones)]
    if not visibles:
        st.caption("No queda ninguna.")
        return
    paginas = -(-len(visibles) // _POR_PAGINA)
    pagina = (
        st.columns([1, 4])[0].number_input(
            f"Página, de {paginas}", 1, paginas, key=f"cam_pagina_{paginas}"
        )
        if paginas > 1
        else 1
    )
    titulos = data.codigo_labels(db_path)
    for lugar in visibles[(pagina - 1) * _POR_PAGINA : pagina * _POR_PAGINA]:
        _unidad(lugar, lugares[lugar], comparacion, db_path, etapa, titulos)


def _lugares_de(tabla: pd.DataFrame) -> list[tuple[str, int | None]]:
    return [
        (c, None if pd.isna(u) else int(u))
        for c, u in zip(tabla["codigo"], tabla["unidad"], strict=True)
    ]


def _clave(etapa: str, lugar: tuple[str, int | None]) -> str:
    return f"{etapa}|{lugar[0]}|{'' if lugar[1] is None else lugar[1]}"


def _unidad(
    lugar: tuple[str, int | None],
    propios: list[cambios.Cambio],
    comparacion: cambios.Comparacion,
    db_path: Path,
    etapa: str,
    titulos: dict[str, str],
) -> None:
    clave = _clave(etapa, lugar)
    llave = f"cam_{clave}"
    if llave not in st.session_state:
        st.session_state[llave] = _leer(db_path).get(clave)
    with st.container(border=True):
        texto = " ".join(comparacion.textos.get(lugar, "").split())
        titulo = titulos.get(lugar[0], lugar[0])
        # El título de un post es su cuenta y el comienzo del mismo texto.
        cuenta, _, resto = titulo.partition(": ")
        st.caption(cuenta if resto and texto.startswith(resto[:20]) else titulo)
        st.markdown(f"<p class='ep-cambio-texto'>{html.escape(texto)}</p>", unsafe_allow_html=True)
        st.markdown("".join(map(_detalle, propios)), unsafe_allow_html=True)
        st.segmented_control(
            "Decisión",
            list(_DECISIONES),
            format_func=_DECISIONES.__getitem__,
            key=llave,
            label_visibility="collapsed",
            on_change=_anotar,
            args=(db_path, clave, llave),
        )


def _campo(campo: str) -> str:
    return cambios.CAMPOS.get(campo, campo.replace("_", " ").replace(".", ", "))


def _legible(valor: str) -> str:
    return graficos.FORIAS_LEGIBLES.get(valor, valor.replace("_", " "))


def _detalle(cambio: cambios.Cambio) -> str:
    """Un resultado: qué era, qué es y por qué, según el modelo."""
    uno = cambio.cual
    if cambio.tipo != "cambia":
        que = "Aparece" if cambio.tipo == "aparece" else "Desaparece"
        rasgos = " · ".join(
            f"{html.escape(_campo(c))}: {html.escape(_legible(v))}"
            for c, v in uno.valores.items()
            if v and c not in ("tipo_emocion", "experienciador", "actor")
        )
        motivo = f"<p class='ep-cambio-motivo'>{html.escape(uno.motivo)}</p>" if uno.motivo else ""
        return (
            f"<div class='ep-cambio'><b>{que} {html.escape(uno.nombre)}</b>"
            f"<p class='ep-cambio-motivo'>{rasgos}</p>{motivo}</div>"
        )
    filas = "".join(
        f"<tr><td>{html.escape(_campo(campo))}</td><td>{html.escape(_legible(antes)) or '—'}</td>"
        f"<td>{html.escape(_legible(despues)) or '—'}</td></tr>"
        for campo, antes, despues in cambio.campos
    )
    motivos = "".join(
        f"<p class='ep-cambio-motivo'>{cuando}: {html.escape(r.motivo)}</p>"
        for cuando, r in (("Antes", cambio.antes), ("Después", cambio.despues))
        if r is not None and r.motivo
    )
    return (
        f"<div class='ep-cambio'><b>{html.escape(uno.nombre)}</b><table>"
        f"<tr><th></th><th>Antes</th><th>Después</th></tr>{filas}</table>{motivos}</div>"
    )
