# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.components.tab_prompts
#
#  Texto exacto de lo que usó cada etapa y qué cambió respecto de otra corrida.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

import difflib
import html
from pathlib import Path

import pandas as pd
import streamlit as st

from emoparse.app import data
from emoparse.pipeline.dag import EMOPARSE_DAG

_TIPOS = {
    "plantilla": "Plantilla",
    "instruccion": "Instrucción",
    "heuristica": "Heurística",
    "conocimiento": "Ontología o repertorio",
    "consulta": "Primera consulta, tal como se envió",
}
_ESTADOS = {
    "igual": "Igual",
    "cambia": "Cambió",
    "aca": "Sólo en esta",
    "alla": "Sólo en la otra",
}


def render(db_path: Path, runs_dir: Path) -> None:
    """Recursos de la corrida, por etapa, y su comparación con otra."""
    recursos = data.get_recursos(db_path)
    if recursos.empty:
        stats = data.get_run_stats(db_path)
        st.info(
            "Esta corrida no tiene guardado el texto de sus prompts: es anterior a que se "
            "conservaran, o sus etapas no usan ninguno."
        )
        st.caption(
            f"Sólo se conocen sus números de versión: prompts {stats['prompt_version'] or '—'}, "
            f"ontología {stats['ontology_version'] or '—'}, "
            f"conocimiento {stats['knowledge_version'] or '—'}."
        )
        return
    presentes = set(recursos["stage"])
    etapas = [e for e in EMOPARSE_DAG.toposort() if e in presentes]
    etapa = st.selectbox("Etapa", etapas, key="prm_etapa")
    propios = recursos[recursos["stage"] == etapa].reset_index(drop=True)
    otra = _elegir_corrida(db_path, runs_dir)
    if otra is None:
        _leer(propios)
    else:
        _comparar(propios, otra, etapa)


def _elegir_corrida(db_path: Path, runs_dir: Path) -> Path | None:
    rutas = {
        r.name: r.path for r in data.list_runs(runs_dir) if r.path.resolve() != db_path.resolve()
    }
    nombre = st.selectbox(
        "Comparar con otra corrida",
        ["", *rutas],
        format_func=lambda n: n or "No comparar",
        key="prm_otra",
    )
    return rutas[nombre] if nombre else None


def _titulo(fila: pd.Series) -> str:
    return f"{_TIPOS.get(fila['tipo'], fila['tipo'])}: {fila['nombre']}"


def _leer(recursos: pd.DataFrame) -> None:
    repetidos = recursos.duplicated(["tipo", "nombre"], keep=False)

    def nombre(i: int) -> str:
        fila = recursos.loc[i]
        return _titulo(fila) + (f", desde {str(fila['desde'])[:16]}" if repetidos[i] else "")

    elegido = st.selectbox("Texto", list(recursos.index), format_func=nombre, key="prm_texto")
    if repetidos.any():
        st.caption(
            "Algún recurso cambió mientras se hacía esta corrida: se conservan sus versiones, con "
            "la fecha en que empezó a usarse cada una."
        )
    fila = recursos.loc[elegido]
    st.code(fila["texto"], language=None, wrap_lines=True)
    st.download_button(
        "Descargar este texto",
        fila["texto"],
        f"{Path(str(fila['nombre'])).stem}.txt",
        on_click="ignore",
        key="prm_bajar",
    )


def comparar(propios: pd.DataFrame, ajenos: pd.DataFrame) -> pd.DataFrame:
    """Estado de cada recurso entre dos corridas, según su última versión.

    Las consultas de muestra no se comparan: dependen del texto analizado.
    """

    def ultimos(tabla: pd.DataFrame) -> dict[tuple[str, str], str]:
        if tabla.empty:
            return {}
        utiles = tabla[tabla["tipo"] != "consulta"].sort_values("desde", kind="stable")
        return {
            (t, n): x
            for t, n, x in zip(utiles["tipo"], utiles["nombre"], utiles["texto"], strict=True)
        }

    aca, alla = ultimos(propios), ultimos(ajenos)
    filas = []
    for clave in sorted({*aca, *alla}):
        uno, otro = aca.get(clave), alla.get(clave)
        estado = (
            "alla"
            if uno is None
            else "aca"
            if otro is None
            else "igual"
            if uno == otro
            else "cambia"
        )
        filas.append((*clave, estado, otro or "", uno or ""))
    return pd.DataFrame(filas, columns=["tipo", "nombre", "estado", "otra", "esta"])


def _comparar(propios: pd.DataFrame, otra: Path, etapa: str) -> None:
    ajenos = data.get_recursos(otra)
    if ajenos.empty or etapa not in set(ajenos["stage"]):
        st.info(f"{otra.stem} no tiene guardados los textos de esta etapa.")
        return
    tabla = comparar(propios, ajenos[ajenos["stage"] == etapa])
    if tabla.empty:
        st.info("Esta etapa no usa plantillas ni recursos que se puedan comparar.")
        return
    st.dataframe(
        pd.DataFrame(
            {
                "Recurso": [_titulo(f) for _, f in tabla.iterrows()],
                "Comparación": tabla["estado"].map(_ESTADOS),
            }
        ),
        width="stretch",
        hide_index=True,
    )
    distintos = tabla[tabla["estado"] == "cambia"]
    if distintos.empty:
        st.caption("No hay textos con cambios.")
        return
    elegido = st.selectbox(
        "Ver qué cambió",
        list(distintos.index),
        format_func=lambda i: _titulo(tabla.loc[i]),
        key="prm_dif",
    )
    fila = tabla.loc[elegido]
    st.markdown(diferencias(fila["otra"], fila["esta"]), unsafe_allow_html=True)
    st.caption(f"Tachado: sólo en {otra.stem}. Resaltado: sólo en esta corrida.")


def diferencias(antes: str, ahora: str, contexto: int = 2) -> str:
    """Renglones que cambiaron, con algunos alrededor."""
    partes = []
    for renglon in difflib.unified_diff(
        antes.splitlines(), ahora.splitlines(), lineterm="", n=contexto
    ):
        if renglon.startswith(("---", "+++")):
            continue
        if renglon.startswith("@@"):
            if partes:
                partes.append("<div class='ep-dif-corte'></div>")
            continue
        clase = {"-": "ep-dif-menos", "+": "ep-dif-mas"}.get(renglon[:1], "ep-dif-igual")
        partes.append(f"<div class='{clase}'>{html.escape(renglon[1:]) or '&nbsp;'}</div>")
    return f"<div class='ep-dif'>{''.join(partes)}</div>"
