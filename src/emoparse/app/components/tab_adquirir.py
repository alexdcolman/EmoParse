"""Constructor de corpus: define y descarga planes sin ejecutar APIs en el UI."""

from __future__ import annotations

import json
from datetime import date

import streamlit as st

from emoparse.acquisition.research_plan import ResearchPlan

_SECTION_NAMES = {
    "El País": "el-pais",
    "Economía": "economia",
    "Sociedad": "sociedad",
    "El Mundo": "el-mundo",
    "Deportes": "deportes",
    "Cultura": "cultura",
    "Universidad": "universidad",
    "Ciencia": "ciencia",
    "Psicología": "psicologia",
}


def _lines(text: str) -> list[str]:
    return [s.strip() for s in text.replace(",", "\n").splitlines() if s.strip()]


def render() -> None:
    st.caption(
        "Definí criterios de adquisición y descargá un plan reproducible. "
        "Esta pantalla no inicia búsquedas ni modifica tus datos."
    )
    source_label = st.radio("Fuente", ["Bluesky", "Página/12"], horizontal=True)
    source = "bluesky" if source_label == "Bluesky" else "pagina12"
    with st.form("investigacion_adquisicion"):
        output = st.text_input(
            "Archivo donde se guardará el corpus",
            "data/investigacion.jsonl" if source == "bluesky" else "data/investigacion.csv",
            help="Ruta relativa a la carpeta de EmoParse. No sobrescribe los registros existentes.",
            key=f"research_output_{source}",
        )
        cols = st.columns(2)
        with cols[0]:
            use_start = st.checkbox("Limitar fecha inicial")
            start = st.date_input("Desde", value=date(2026, 1, 1), disabled=not use_start)
        with cols[1]:
            use_end = st.checkbox("Limitar fecha final")
            end = st.date_input("Hasta", value=date.today(), disabled=not use_end)
        if source == "bluesky":
            accounts = _lines(
                st.text_area(
                    "Cuentas públicas o DID (una por línea)",
                    help="El DID permite consultar una cuenta aunque cambie de nombre. Con temas, se filtran sus publicaciones.",
                )
            )
            sections: list[str] = []
            subtypes: list[str] = []
            text_field = "either"
            language = st.text_input("Idioma (opcional, ej. es)", value="es").strip() or None
            include_reposts = st.checkbox("Incluir reposts puros", value=False)
            profiles = st.checkbox("Completar metadatos públicos de los perfiles", value=True)
        else:
            accounts = []
            selected_sections = st.multiselect(
                "Secciones",
                list(_SECTION_NAMES),
                default=["El País", "Economía"],
                placeholder="Elegir",
            )
            sections = [_SECTION_NAMES[s] for s in selected_sections]
            subtypes = st.multiselect(
                "Tipos de artículo",
                ["static", "lbp_article"],
                default=["static"],
                placeholder="Elegir",
            )
            field_label = st.radio("Buscar en", ["Título o cuerpo", "Solo título", "Solo cuerpo"])
            text_field = {
                "Título o cuerpo": "either",
                "Solo título": "title",
                "Solo cuerpo": "body",
            }[field_label]
            language = None
            include_reposts = False
            profiles = False
        st.markdown("#### Selección temática")
        st.caption(
            "Se pueden combinar palabras completas, expresiones exactas y hashtags (solo Bluesky)."
        )
        c1, c2 = st.columns(2)
        with c1:
            keywords = _lines(st.text_area("Palabras clave (una por línea)"))
        with c2:
            phrases = _lines(st.text_area("Sintagmas exactos (uno por línea)"))
        hashtags = _lines(st.text_area("Hashtags (uno por línea)")) if source == "bluesky" else []
        match = st.radio("Cómo combinar los términos", ["Alguno", "Todos"], horizontal=True)
        limit = st.number_input("Máximo de documentos incorporados", min_value=1, value=100)
        max_examined = st.number_input(
            "Máximo de candidatos examinados por búsqueda (artículos: global)",
            min_value=1,
            value=500,
        )
        per_seed = (
            st.number_input(
                "Máximo por cuenta o consulta (0 = reparto equilibrado)",
                min_value=0,
                value=0,
            )
            if source == "bluesky"
            else 0
        )
        submitted = st.form_submit_button("Preparar plan")
    if not submitted:
        return
    data = {
        "version": "emoparse.corpus_plan.v1",
        "source": source,
        "output": output,
        "from": start.isoformat() if use_start else None,
        "to": end.isoformat() if use_end else None,
        "limit": int(limit),
        "max_examined": int(max_examined),
        "max_per_seed": int(per_seed) if per_seed else None,
        "accounts": accounts,
        "keywords": keywords,
        "phrases": phrases,
        "hashtags": hashtags,
        "sections": sections,
        "subtypes": subtypes,
        "text_field": text_field,
        "match": "any" if match == "Alguno" else "all",
        "lang": language,
        "include_reposts": include_reposts,
        "with_author_profile": profiles,
    }
    try:
        plan = ResearchPlan.from_dict(data)
    except ValueError as exc:
        st.error(f"Revisá la selección: {exc}")
        return
    st.success("Plan válido. Descargalo y ejecutalo desde la carpeta del proyecto.")
    st.download_button(
        "Descargar plan (.json)",
        data=json.dumps(plan.to_dict(), ensure_ascii=False, indent=2),
        file_name="plan_corpus.json",
        mime="application/json",
    )
    st.code(
        ".venv/bin/python scripts/adquirir_corpus.py "
        "--plan ~/Downloads/plan_corpus.json --dry-run\n"
        ".venv/bin/python scripts/adquirir_corpus.py "
        "--plan ~/Downloads/plan_corpus.json",
        language="bash",
    )
    if source == "bluesky" and accounts:
        st.markdown("#### Seguimiento de cuentas por períodos")
        st.caption(
            "El mismo plan puede utilizarse para reunir capturas sucesivas. Cada período "
            "conserva su corpus y registra las consultas, los límites y las identidades DID "
            "observadas. Un período sin posts recuperados no demuestra inactividad."
        )
        st.code(
            ".venv/bin/python scripts/seguir_cuentas.py "
            "--plan ~/Downloads/plan_corpus.json "
            "--carpeta runs/seguimiento_cuentas "
            "--desde 2026-11-01 --hasta 2026-11-07 --dry-run\n"
            ".venv/bin/python scripts/seguir_cuentas.py "
            "--plan ~/Downloads/plan_corpus.json "
            "--carpeta runs/seguimiento_cuentas "
            "--desde 2026-11-01 --hasta 2026-11-07",
            language="bash",
        )
    st.info(
        "La búsqueda no garantiza exhaustividad histórica. Se guardan los criterios, "
        "los límites, los resultados y las incidencias en un informe junto al corpus."
    )
