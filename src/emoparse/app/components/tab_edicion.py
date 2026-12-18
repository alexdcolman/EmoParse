# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.components.tab_edicion
#
#  Edición: qué textos usa una etapa, cambiarlos en una versión nueva y armar la
#  orden que la prueba en algunos textos. No ejecuta nada ni toca una corrida.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import hashlib
import html
from pathlib import Path

import pandas as pd
import streamlit as st

from emoparse.app import data, edicion, etapas, rehacer
from emoparse.app.components.tab_prompts import diferencias
from emoparse.app.revision_overlay import (
    OverlayCorruptError,
    RevisionOverlay,
    default_overlay_path,
)
from emoparse.core import versiones
from emoparse.core.versiones import Clave, Version

#: Textos cambiados y todavía sin guardar, con aquello de lo que se partió.
_CAMBIOS = "_edi_cambios"
_CORRIDA = "corrida"
_PROYECTO = "proyecto"


def render(vista: Path, original: Path) -> None:
    """Elegir la etapa, cambiar sus textos, guardar la versión y probarla."""
    hechas = etapas.con_resultados(original)
    opciones = [e for e in etapas.ETAPAS if e in hechas]
    if not opciones:
        st.info("Esta corrida todavía no tiene resultados de ninguna etapa.")
        return
    if st.session_state.get("edi_etapa") not in opciones:
        st.session_state["edi_etapa"] = "emotions" if "emotions" in opciones else opciones[0]
    izquierda, derecha = st.columns(2)
    etapa = izquierda.selectbox(
        "Etapa", opciones, format_func=lambda e: etapas.ETAPAS[e].nombre, key="edi_etapa"
    )
    izquierda.caption(etapas.ETAPAS[etapa].decide)
    recursos = data.get_recursos(original)
    usados = edicion.usados(recursos)
    desde = _partir_de(derecha, usados)
    version = _editar(etapa, original, recursos, usados, desde)
    st.markdown("### Probarla")
    if st.session_state[_CAMBIOS][1]:
        st.caption("Hay cambios sin guardar: se prueba una versión guardada.")
        return
    _probar(etapa, version, vista, original)


# ══════════════════════════════════════════════════════════════════════════════
#  Textos
# ══════════════════════════════════════════════════════════════════════════════


def _partir_de(lugar, usados: dict[Clave, str]) -> Version | str:
    """La corrida abierta, el proyecto de hoy o una versión guardada."""
    guardadas = {v.nombre: v for v in versiones.listar()}
    opciones = [*([_CORRIDA] if usados else []), _PROYECTO, *guardadas]
    nombres = {_CORRIDA: "Los textos que usó esta corrida", _PROYECTO: "Los textos del proyecto"}
    if proxima := st.session_state.pop("_edi_proxima", None):
        st.session_state["edi_desde"] = proxima
    if st.session_state.get("edi_desde") not in opciones:
        st.session_state["edi_desde"] = opciones[0]
    elegido = lugar.selectbox(
        "Partir de",
        opciones,
        format_func=lambda o: nombres.get(o, f"La versión {o}"),
        key="edi_desde",
    )
    if elegido in guardadas and (nota := guardadas[elegido].nota):
        lugar.caption(nota)
    elif elegido == _CORRIDA and (otros := edicion.distintos(usados)):
        lugar.caption(
            "El proyecto cambió después de esta corrida: "
            + ", ".join(n for _, n in otros)
            + ". Partiendo de la corrida, esa diferencia no se mezcla con la tuya."
        )
    return guardadas.get(elegido, elegido)


def _base(clave: Clave, usados: dict[Clave, str], desde: Version | str) -> str | None:
    if isinstance(desde, Version) and clave in desde.claves:
        return desde.texto(clave)
    if desde == _CORRIDA and clave in usados:
        return usados[clave]
    return edicion.del_proyecto(clave)


def _editar(
    etapa: str,
    original: Path,
    recursos: pd.DataFrame,
    usados: dict[Clave, str],
    desde: Version | str,
) -> Version | None:
    """El editor. Devuelve la versión que conviene probar, si hay alguna."""
    contexto = (str(original), getattr(desde, "nombre", desde))
    guardado = st.session_state.get(_CAMBIOS)
    if guardado is None or guardado[0] != contexto:
        if guardado and guardado[1]:
            st.warning("Los cambios sin guardar eran sobre otros textos y se descartaron.")
        guardado = st.session_state[_CAMBIOS] = (contexto, {})
    cambios: dict[Clave, str] = guardado[1]
    genero = rehacer.leer_origen(original).genero
    claves = [
        c for c in etapas.textos(etapa, genero, recursos) if edicion.del_proyecto(c) is not None
    ]
    if not claves:
        st.info("Los textos de esta etapa no están en la carpeta del proyecto.")
        return None
    cual = st.radio(
        "Texto",
        claves,
        format_func=lambda c: f"{edicion.TIPOS[c[0]]}: {_corto(c[1])}",
        horizontal=True,
        key=f"edi_texto_{etapa}",
    )
    if isinstance(desde, Version):
        st.caption(
            f"La versión {desde.nombre} cambia: {', '.join(_corto(n) for _, n in desde.claves)}."
        )
    base = _base(cual, usados, desde) or ""
    llave = "edi_area_" + hashlib.sha256(repr((contexto, cual)).encode()).hexdigest()[:16]
    texto = st.text_area(
        _corto(cual[1]),
        value=cambios.get(cual, base),
        height=460,
        key=llave,
        label_visibility="collapsed",
        help="Los nombres entre llaves dobles los completa el programa.",
    )
    if texto != base:
        cambios[cual] = texto
    else:
        cambios.pop(cual, None)
    graves = False
    for aviso in edicion.revisar(cual, texto, base) if cual in cambios else ():
        (st.error if aviso.grave else st.info)(aviso.texto)
        graves = graves or aviso.grave
    if cual in cambios and not graves:
        _tamano(etapa, recursos, base, texto, original)
        with st.expander("Ver qué cambió"):
            st.markdown(diferencias(base, texto), unsafe_allow_html=True)
    graves = graves or any(
        a.grave
        for c, t in cambios.items()
        for a in edicion.revisar(c, t, _base(c, usados, desde) or "")
    )
    nueva = _guardar(etapa, cambios, usados, desde, graves)
    return nueva or (desde if isinstance(desde, Version) else None)


def _corto(nombre: str) -> str:
    corto = nombre.removeprefix("heuristicas/")
    for parte, como in (("_system", "instrucciones"), ("_user", "pedido")):
        if parte in corto:
            propio, resto = corto.split(parte)
            return f"{como}{' para posts' if resto == '_tuit' else resto} ({propio})"
    return corto


def _tamano(etapa: str, recursos: pd.DataFrame, base: str, texto: str, original: Path) -> None:
    """Cuánto crece la consulta, con la de muestra como referencia."""
    diferencia = edicion.tokens(texto) - edicion.tokens(base)
    if not diferencia:
        return
    frase = f"{'Suma' if diferencia > 0 else 'Quita'} unos {abs(diferencia)} tokens por consulta"
    muestra = edicion.consulta_de_muestra(recursos, etapa)
    config = rehacer.leer_origen(original).config
    modelo = config.models.get(config.pipeline.stages.get(etapa, "")) if config else None
    if muestra and modelo is not None:
        frase += (
            f": la de muestra pasaría de unos {edicion.tokens(muestra)} a "
            f"{edicion.tokens(muestra) + diferencia}. El modelo admite {modelo.context_length} "
            "entre consulta y respuesta"
        )
    st.caption(frase + ". Es un cálculo aproximado.")


def _guardar(
    etapa: str,
    cambios: dict[Clave, str],
    usados: dict[Clave, str],
    desde: Version | str,
    graves: bool,
) -> Version | None:
    if not cambios:
        ultima = st.session_state.get("_edi_guardada")
        return next((v for v in versiones.listar() if v.nombre == ultima), None)
    st.markdown("### Guardar la versión")
    st.caption("Cambia: " + ", ".join(_corto(n) for _, n in cambios) + ".")
    uno, dos, tres = st.columns([1.2, 3, 1], vertical_alignment="bottom")
    nombre = uno.text_input("Nombre", edicion.nombre_libre(etapa), key=f"edi_nombre_{etapa}")
    nota = dos.text_input(
        "Qué querés mejorar", key="edi_nota", placeholder="No tomar la ironía como alegría"
    )
    if tres.button("Guardar", type="primary", width="stretch", disabled=graves, key="edi_guardar"):
        base = desde if isinstance(desde, Version) else None
        propios = usados if desde == _CORRIDA else {}
        try:
            version = versiones.guardar(
                nombre.strip(), edicion.para_guardar(cambios, propios, base), nota=nota, desde=base
            )
        except versiones.VersionError as error:
            st.error(str(error))
            return None
        st.session_state["_edi_guardada"] = version.nombre
        st.session_state[_CAMBIOS] = None
        # El selector de arriba ya se dibujó: se cambia en la vuelta siguiente.
        st.session_state["_edi_proxima"] = version.nombre
        st.rerun()
    if graves:
        st.caption("Se puede guardar cuando se corrijan los errores.")
    return None


# ══════════════════════════════════════════════════════════════════════════════
#  Prueba
# ══════════════════════════════════════════════════════════════════════════════

_ALCANCES = {
    "recorte": "Los del recorte abierto",
    "objetadas": "Lo que objetó el juez",
    "corregidas": "Lo que corregí al revisar",
    "elegir": "Elegir textos",
}


def _unidades(vista: Path, original: Path) -> dict[str, dict[str, set[int]]]:
    """Por alcance, las unidades de cada texto; vacías si va entero."""
    codigos = {c for c, _ in data.list_discursos(vista)}

    def agrupar(lugares) -> dict[str, set[int]]:
        salida: dict[str, set[int]] = {}
        for codigo, unidad in lugares:
            if codigo in codigos:
                salida.setdefault(codigo, set()).add(unidad)
        return salida

    try:
        revision = RevisionOverlay(default_overlay_path(original))
        corregidas = [(c, f) for c, f, _, _ in revision.iter_emocion_overrides()]
        corregidas += [(c, f) for c, f, _ in revision.iter_borradas()]
    except OverlayCorruptError:
        corregidas = []
    return {
        "recorte": {c: set() for c in codigos},
        "objetadas": agrupar(data.get_objetadas(vista)),
        "corregidas": agrupar(corregidas),
    }


def _probar(etapa: str, version: Version | None, vista: Path, original: Path) -> None:
    """Con qué textos y la orden de terminal."""
    posibles = _unidades(vista, original)
    alcances = [a for a in _ALCANCES if a == "elegir" or posibles.get(a)]
    alcance = st.radio(
        "En qué textos",
        alcances,
        format_func=_ALCANCES.__getitem__,
        horizontal=True,
        key="edi_alcance",
    )
    if alcance == "elegir":
        titulos = data.codigo_labels(original)
        elegidos = st.multiselect(
            "Textos",
            [c for c, _ in data.list_discursos(original)],
            format_func=lambda c: titulos.get(c, c),
            key="edi_textos",
            placeholder="Elegir",
        )
        lugares: dict[str, set[int]] = {c: set() for c in elegidos}
    else:
        lugares = posibles[alcance]
    if not lugares:
        st.caption("Elegí al menos un texto.")
        return
    hechas = etapas.con_resultados(original)
    despues = [e for e in etapas.dependientes(etapa) if e in hechas and e in etapas.ETAPAS]
    siguientes = bool(despues) and st.toggle(
        "Rehacer también las etapas que dependen de ésta",
        key="edi_siguientes",
        help=", ".join(etapas.nombre(e) for e in despues)
        + ". Si no, en la corrida nueva quedan vacías: lo que tenían salió del resultado anterior.",
    )
    entera = etapa in ("summarizer", "metadata", "enunciation") or data.has_posts(original)
    unidades = {} if entera else {c: tuple(sorted(u)) for c, u in lugares.items() if u}
    pedido = rehacer.Pedido(
        original.resolve(),
        etapa,
        version.nombre if version else "",
        tuple(sorted(lugares)),
        unidades,
        siguientes,
    )
    pedido = rehacer.acomodar(pedido)
    _resumir(pedido, version, original)
    try:
        origen, _ = rehacer.revisar(pedido)
    except rehacer.RehacerError as error:
        st.info(str(error))
        return
    destino = pedido.destino()
    if destino.exists():
        st.success(
            f"Ya está hecha en {destino.name}. Abrila en «Corrida» y entrá a «Antes y después»."
        )
        return
    if st.button("Armar la orden", type="primary", key="edi_orden"):
        st.session_state["_edi_pedido"] = pedido.a_dict()
    if st.session_state.get("_edi_pedido") != pedido.a_dict():
        return
    st.code(rehacer.orden(rehacer.guardar_pedido(pedido)), language="bash", wrap_lines=True)
    modelo = origen.config and origen.config.pipeline.stages.get(etapa)
    servidor = modelo and origen.config.models[modelo].backend == "llama_server"  # type: ignore[union-attr]
    st.caption(
        "Va en la terminal, en la carpeta del proyecto y con el entorno activado."
        + (f" Necesita el servidor del modelo {modelo} abierto." if servidor else "")
        + " Si se corta, la misma orden sigue donde quedó. Al terminar, abrí la corrida nueva y "
        "entrá a «Antes y después»."
    )


def _resumir(pedido: rehacer.Pedido, version: Version | None, original: Path) -> None:
    """Qué se va a hacer, en una oración, y cuánto tardaría."""
    textos = len(pedido.textos)
    cuanto = f"{textos} texto{'s' if textos != 1 else ''}"
    if pedido.unidades:
        n = sum(len(u) for u in pedido.unidades.values())
        cuanto = f"{n} unidad{'es' if n != 1 else ''} de {cuanto}"
    contexto = len(rehacer.con_contexto(original, pedido.textos)) - textos
    partes = [
        f"Rehace **{etapas.nombre(pedido.etapa)}** en {cuanto}, con "
        + (f"la versión **{html.escape(version.nombre)}**." if version else "los mismos textos.")
    ]
    if version is None:
        partes.append("Sin cambios sirve de control: muestra cuánto varía el modelo por su cuenta.")
    if contexto > 0:
        partes.append(
            f"Suma {contexto} posts a los que responden o que citan, porque el modelo los lee como "
            "contexto."
        )
    if minutos := _minutos(pedido, original):
        partes.append(minutos)
    st.markdown(" ".join(partes))


def _minutos(pedido: rehacer.Pedido, original: Path) -> str:
    """Lo que tardó por unidad en la corrida de origen, por las que se rehacen."""
    cuales = etapas.a_rehacer(pedido.etapa, pedido.siguientes, etapas.con_resultados(original))
    total = rehacer.tiempo(original, cuales, pedido)
    if total is None:
        return ""
    minutos = round(total / 60)
    cuanto = f"unos {minutos} minutos" if minutos > 1 else "alrededor de un minuto"
    return f"A la velocidad de esa corrida, tarda {cuanto}."
