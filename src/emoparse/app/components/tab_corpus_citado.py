"""Corpus citado: los posts de la corrida junto a los que responden, citan o repostean."""

from __future__ import annotations

from pathlib import Path

import streamlit as st

from emoparse.analysis import relaciones as analisis
from emoparse.app import data
from emoparse.app.components import _relaciones

_MARCOS = {"bola_de_nieve": "se reunieron porque la muestra los nombra"}


def render(db_path: Path, original: Path) -> None:
    """Lee cada vínculo como unidad, sin sumar los posts de los dos corpus."""
    satelites = data.get_satelites(db_path, original)
    if not satelites:
        st.info("Esta corrida todavía no tiene un corpus citado.")
        st.markdown(
            "Se arma con los posts que tu muestra responde, cita o repostea y que no capturó. "
            "Queda en un archivo aparte, que después se analiza como cualquier corrida:"
        )
        st.code(
            f"emoparse cite-corpus --db '{original}' --max 200",
            language="bash",
        )
        return
    elegido = satelites[-1]
    if len(satelites) > 1:
        elegido = st.selectbox(
            "Corpus citado",
            satelites[::-1],
            format_func=lambda s: f"{Path(s['satellite_path']).stem} ({s['created_at'][:10]})",
            key="citado_cual",
        )
    if elegido["ruta"] is None:
        st.warning(f"No se encuentra el archivo del corpus citado: {elegido['satellite_path']}")
        return
    ruta = elegido["ruta"]
    propios, citados = data.get_posts_con_foria(db_path), data.get_posts_con_foria(ruta)
    analizado = bool(data.get_forias(ruta))
    relaciones = analisis.con_satelite(
        data.get_vinculos_de_satelite(ruta), propios, citados, analizado
    )
    if relaciones.empty:
        st.info("Ningún vínculo del corpus citado parte de los textos elegidos.")
        return
    motivo = _MARCOS.get(elegido["marco"], f"marco: {elegido['marco']}")
    st.markdown(
        f"**Son dos muestras distintas.** La tuya tiene {len(propios)} posts, elegidos con el "
        f"criterio de tu corpus. Los {len(citados)} del corpus citado {motivo}. Por eso acá se "
        "cuentan vínculos y nunca se suman posts de uno y otro."
    )
    if not analizado:
        _como_analizarlo(ruta)
    relaciones = _relaciones.elegir_tipos(relaciones, "citado")
    if analizado:
        _relaciones.mostrar_tonos(relaciones)
    _relaciones.leer(relaciones, "citado", "vinculos_corpus_citado.csv")


def _como_analizarlo(ruta: Path) -> None:
    """El análisis se suma a la misma base, que conserva los vínculos."""
    with st.expander("El corpus citado todavía no tiene emociones: cómo analizarlo"):
        st.markdown(
            "Descargá sus posts y corré el análisis sobre el mismo archivo. Los vínculos con tu "
            "corpus se conservan. Para que sea comparable, usá la misma configuración."
        )
        nombre = f"{ruta.stem}.jsonl"
        st.download_button(
            "Descargar los posts",
            data.posts_en_jsonl(ruta),
            file_name=nombre,
            mime="application/x-ndjson",
            key="citado_jsonl",
        )
        corrida = data.get_run_stats(ruta)["run_id"]
        st.code(
            f"emoparse run --config config.yaml --genre tuit --resume \\\n"
            f"  --run-id '{corrida}' \\\n  --db '{ruta}' \\\n"
            f'  --input "$HOME/Downloads/{nombre}"',
            language="bash",
        )
