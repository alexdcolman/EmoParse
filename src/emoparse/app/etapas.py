# ══════════════════════════════════════════════════════════════════════════════
#  emoparse.app.etapas
#
#  Qué hace cada etapa del análisis, qué textos usa y cuáles dependen de ella.
#  Sólo las que se pueden editar y rehacer desde el Taller.
# ══════════════════════════════════════════════════════════════════════════════

from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

from emoparse.core.prompts import _loader
from emoparse.core.versiones import Clave
from emoparse.pipeline.dag import EMOPARSE_DAG


@dataclass(frozen=True)
class Etapa:
    id: str
    nombre: str
    #: Qué decide, para reconocerla desde un resultado.
    decide: str
    plantillas: tuple[str, ...] = ()
    conocimiento: tuple[str, ...] = ()
    #: Sin modelo: se rehace en segundos.
    con_modelo: bool = True


_TODAS = (
    Etapa(
        "summarizer",
        "Resumen",
        "El resumen del texto que reciben las demás etapas.",
        (
            *("summarizer_system_fragmento", "summarizer_user_fragmento"),
            *("summarizer_system_global", "summarizer_user_global"),
        ),
    ),
    Etapa(
        "metadata",
        "Tipo de discurso y lugar",
        "El tipo de discurso, la ciudad y el país.",
        ("metadata_system", "metadata_user"),
        ("tipos_discurso.json",),
    ),
    Etapa(
        "enunciation",
        "Escena enunciativa",
        "Quién enuncia, a quién se dirige y qué colectivos construye.",
        ("enunciation_system", "enunciation_user", "enunciator_id_system"),
        (
            *("heuristicas/enunciation.md", "colectivos.json", "destinatarios_indicadores.json"),
            *("tipos_discurso.json", "enunciacion_kb.json"),
        ),
    ),
    Etapa(
        "actors",
        "Actores",
        "Qué actores nombra cada frase y cómo.",
        ("actors_system", "actors_user"),
        ("heuristicas/actors.md",),
    ),
    Etapa(
        "emotions",
        "Detección de emociones",
        "Qué emoción hay, quién la siente y ante qué.",
        ("emotions_system", "emotions_user"),
        ("heuristicas/emotions.md", "configuraciones_emocion.json", "emociones.json"),
    ),
    Etapa(
        "normalize_emotions",
        "Nombres de las emociones",
        "Con qué nombre común se agrupan las variantes de una emoción.",
        (),
        ("catalogo_normalizacion_emociones.json",),
        con_modelo=False,
    ),
    Etapa(
        "characterizer",
        "Caracterización",
        "La foria, la intensidad, la duración y los demás rasgos de cada emoción.",
        ("characterizer_system", "characterizer_user"),
        ("heuristicas/characterizer.md",),
    ),
    Etapa(
        "actants",
        "Actantes",
        "El mediador, los verificadores, el operador y la polaridad.",
        ("actants_system", "actants_user"),
        ("heuristicas/actants.md",),
    ),
    Etapa(
        "deixis",
        "Deixis",
        "A quién refieren «yo», «nosotros» o «ustedes».",
        ("deixis_system", "deixis_user"),
    ),
    Etapa(
        "modalidad",
        "Modalidad de los referentes",
        "De qué manera una marca nombra a su referente.",
        ("modalidad_system", "modalidad_user"),
        ("heuristicas/modalidad.md",),
    ),
    Etapa(
        "semas",
        "Semas",
        "Los rasgos de significado de cada referente.",
        ("semas_system", "semas_user"),
        ("semas.json",),
    ),
    Etapa(
        "emoji_affect",
        "Afecto de los emojis",
        "Qué emoción aporta cada emoji en su contexto.",
        ("emoji_affect_system", "emoji_affect_user"),
        ("emoji_afecto.json", "heuristicas/emoji.md"),
    ),
    Etapa(
        "hashtag_semiotics",
        "Función de los hashtags",
        "Para qué se usa cada hashtag.",
        ("hashtag_semiotics_system", "hashtag_semiotics_user"),
        ("heuristicas/hashtags.md",),
    ),
    Etapa(
        "tecno_usage",
        "Menciones y recursos gráficos",
        "Para qué se menciona a una cuenta o se escribe en mayúsculas.",
        ("tecno_usage_system", "tecno_usage_user"),
        ("heuristicas/tecno_usage.md",),
    ),
    Etapa(
        "reframing",
        "Reencuadre de lo citado",
        "Qué hace un post con lo que cita.",
        ("reframing_system", "reframing_user"),
        ("heuristicas/reframing.md",),
    ),
    Etapa(
        "vision_describe",
        "Descripción de imágenes",
        "Qué se ve en una imagen adjunta.",
        ("vision_describe_system", "vision_describe_user"),
    ),
    Etapa(
        "judge",
        "Juez automático",
        "Qué emociones objeta y qué corrección sugiere.",
        ("judge_system", "judge_user"),
        ("heuristicas/judge.md",),
    ),
)

ETAPAS: dict[str, Etapa] = {
    e.id: e for nombre in EMOPARSE_DAG.toposort() for e in _TODAS if e.id == nombre
}

#: Completan a otra etapa sin usar ningún modelo: sin ellas su resultado no se ve.
ACOMPANAN = {"emotions": ("explode_emotions", "normalize_emotions")}

#: Quedan afuera de lo que se rehace: un segundo pase que no se usa y un módulo aparte.
_AJENAS = frozenset({"emotions_pass2", "valoraciones"})


def con_resultados(db_path: Path) -> frozenset[str]:
    """Etapas que dejaron algo en la corrida."""
    from emoparse.app import data

    estados = [s for s in data.get_stage_statuses(db_path) if s.completed]
    # Una etapa puede tener algo escrito por otra; si la corrida lleva registro, manda.
    corridas = frozenset(s.stage for s in estados if s.ejecutada)
    return corridas or frozenset(s.stage for s in estados)


def nombre(etapa: str) -> str:
    return ETAPAS[etapa].nombre if etapa in ETAPAS else etapa


def textos(etapa: str, genero: str | None, recursos: pd.DataFrame | None = None) -> list[Clave]:
    """Lo que se puede editar de una etapa, con lo que cambia en cada género.

    Si la corrida anotó lo que usó, manda esa anotación.
    """
    if recursos is not None and not recursos.empty:
        propios = recursos[(recursos["stage"] == etapa) & (recursos["tipo"] != "consulta")]
        usados = list(dict.fromkeys(zip(propios["tipo"], propios["nombre"], strict=True)))
        if usados:
            return sorted(usados, key=lambda c: (_ORDEN.get(c[0], 9), c[1]))
    e = ETAPAS[etapa]
    propia = suma = None
    if genero:
        from emoparse.genres import get_genre
        from emoparse.genres.registry import GenreRegistryError

        try:
            declarado = get_genre(genero)
        except GenreRegistryError:
            declarado = None
        if declarado is not None:
            propia = declarado.prompt_overrides.get(etapa)
            suma = declarado.heuristics_overrides.get(etapa)
    plantillas = [propia if propia and n == f"{etapa}_system" else n for n in e.plantillas]
    archivos = [*e.conocimiento, *([suma] if suma else [])]
    return [("plantilla", n) for n in plantillas if _loader.existe(n)] + [
        ("heuristica" if n.endswith(".md") else "conocimiento", n)
        for n in sorted(archivos, key=lambda n: not n.endswith(".md"))
    ]


_ORDEN = {"plantilla": 0, "heuristica": 1, "conocimiento": 2}


def dependientes(etapa: str) -> tuple[str, ...]:
    """Etapas que usan su resultado, directa o indirectamente, en orden."""
    # El nombre común agrupa en las vistas; las demás leen el que escribió el modelo.
    if etapa == "normalize_emotions":
        return ()
    halladas = {etapa}
    for otra in EMOPARSE_DAG.toposort():
        if halladas & set(EMOPARSE_DAG.todas_de(otra)):
            halladas.add(otra)
    return tuple(e for e in EMOPARSE_DAG.toposort() if e in halladas and e != etapa)


def a_rehacer(etapa: str, siguientes: bool, hechas: Collection[str]) -> tuple[str, ...]:
    """Qué se ejecuta: la etapa, lo que la completa y, si se pide, lo que depende de ella."""
    elegidas = {etapa, *ACOMPANAN.get(etapa, ())}
    if siguientes:
        elegidas |= {e for e in dependientes(etapa) if e in hechas}
    return _en_orden(elegidas - _AJENAS)


def _en_orden(etapas: Iterable[str]) -> tuple[str, ...]:
    presentes = set(etapas)
    return tuple(e for e in EMOPARSE_DAG.toposort() if e in presentes)
