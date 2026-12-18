"""Capa de investigación nativa y de solo lectura, común a UI y exportación.

Las agregaciones describen anotaciones discursivas, no estados mentales; las
categorías históricas no se convierten al estatuto de realización B1.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Mapping
from datetime import date
from pathlib import Path
from typing import Any

UNIDADES = (
    "codigo",
    "unidad_idx",
    "genero",
    "fecha",
    "periodo_iso_semana",
    "autor_cuenta",
    "enunciador",
    "tipo_discursivo",
    "titulo",
    "url",
    "texto",
    "n_emociones",
    "n_emociones_normalizadas",
    "n_juez_cuestionadas",
    "n_juez_error",
    "n_alertas_validacion",
    "version_ontologia",
    "version_schema",
)
RELACIONES = (
    "codigo",
    "unidad_idx",
    "emocion_idx",
    "clave_emocion",
    "genero",
    "fecha",
    "periodo_iso_semana",
    "autor_cuenta",
    "enunciador",
    "tipo_discursivo",
    "titulo",
    "url",
    "fragmento",
    "experienciador",
    "experienciador_marca",
    "experienciador_canonico",
    "fuente",
    "fuente_marca",
    "fuente_canonico",
    "emocion_original",
    "emocion_canonica",
    "normalizacion_estado",
    "foria",
    "temporalidad",
    "tipo_atribucion",
    "estatuto_realizacion",
    "hipotetica",
    "modo_existencia_historico",
    "clasificacion_existencia",
    "juez_estado",
    "n_propuestas_juez",
    "n_alertas_validacion",
    "validadores",
    "revision_humana",
    "version_ontologia",
    "version_schema",
)
DOCUMENTOS = (
    "codigo",
    "genero",
    "fecha",
    "autor_cuenta",
    "titulo",
    "url",
    "n_unidades",
    "n_unidades_con_emocion",
    "n_emociones",
    "n_emociones_normalizadas",
    "n_emociones_sin_equivalencia",
    "n_emociones_sin_normalizacion",
    "n_juez_cuestionadas",
    "n_juez_error",
    "n_alertas_validacion",
)
CUENTAS = (
    "genero",
    "autor_cuenta",
    "periodo_iso_semana",
    "n_posts",
    "n_unidades",
    "n_unidades_con_emocion",
    "n_emociones",
    "n_emociones_canonicas",
    "n_autoatribuidas",
    "n_heteroatribuidas",
    "n_atribucion_sin_marcar",
    "n_euforicas",
    "n_disforicas",
    "n_otra_foria",
    "n_juez_cuestionadas",
    "n_juez_error",
    "n_modo_historico",
    "n_estatuto_moderno",
    "advertencia",
)
PERFILES = (
    "plataforma",
    "handle",
    "display_name",
    "bio",
    "seguidores",
    "siguiendo",
    "verificado",
    "updated_at",
)
RESUMEN = ("indicador", "cantidad", "interpretacion")


def _json(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if value is None:
        return {}
    try:
        result = json.loads(value)
    except (ValueError, TypeError):
        return {}
    return result if isinstance(result, dict) else {}


def _tables(con: sqlite3.Connection) -> set[str]:
    return {str(row[0]) for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def _cols(con: sqlite3.Connection, table: str) -> set[str]:
    return {str(row[1]) for row in con.execute(f"PRAGMA table_info({table})")}


def _text(value: Any) -> str:
    return "" if value is None else str(value)


def _iso_week(value: str) -> str:
    if not value:
        return ""
    try:
        parsed = date.fromisoformat(value[:10])
    except ValueError:
        return ""
    year, week, _ = parsed.isocalendar()
    return f"{year}-W{week:02d}"


def _write(folder: Path, name: str, header: tuple[str, ...], rows: list[dict[str, Any]]) -> None:
    with (folder / name).open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=header, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _genre_run(con: sqlite3.Connection, versions: Mapping[str, Any], given: str | None) -> str:
    if given:
        if given not in {"tuit", "discurso_presidencial", "articulo_periodistico"}:
            raise ValueError("Género no compatible")
        return given
    conf = _json(versions.get("config"))
    declared = conf.get("_emoparse", {}).get("genre", {}).get("genre_id")
    if declared in {"tuit", "discurso_presidencial", "articulo_periodistico"}:
        return str(declared)
    return _genre(con, None)


def _genre(con: sqlite3.Connection, given: str | None) -> str:
    if given:
        return given
    if "posts" in _tables(con):
        has_posts = con.execute("SELECT EXISTS(SELECT 1 FROM posts LIMIT 1)").fetchone()[0]
        if has_posts:
            return "tuit"
    # La base histórica no siempre registra el género en una columna propia.
    # Se exige elegirlo explícitamente cuando no hay posts.
    raise ValueError("Para bases sin posts, especificar --genero explícitamente.")


def _judge(row: dict[str, Any] | None) -> str:
    if row is None:
        return "sin_dictamen"
    if row["judge_error"]:
        return "error"
    if row["coherente"] is None:
        return "sin_dictamen"
    return "favorable" if int(row["coherente"]) else "cuestionado"


def _proposals_count(raw: Any) -> int:
    if not isinstance(raw, str):
        return 0
    try:
        parsed = json.loads(raw)
    except (ValueError, TypeError):
        return 0
    return len(parsed) if isinstance(parsed, list) else 0


def _normalization(row: dict[str, Any]) -> str:
    if row["tipo_emocion_canonico"]:
        return "normalizada"
    return "sin_equivalencia" if row["normalize_emotions_version"] else "no_ejecutada"


def _fetch_dicts(con: sqlite3.Connection, table: str) -> list[dict[str, Any]]:
    return [dict(row) for row in con.execute(f'SELECT * FROM "{table}"')]


def cuentas_por_semana(
    documentos: list[dict[str, Any]],
    unidades: list[dict[str, Any]],
    relaciones: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Una fila por cuenta y semana en los corpus de posts; vacío en los demás.

    Posts y unidades se cuentan todos; las emociones, sólo las recibidas.
    """
    posts = [d for d in documentos if d["genero"] == "tuit"]
    por_texto: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for relacion in relaciones:
        por_texto[relacion["codigo"]].append(relacion)
    n_unidades = Counter(u["codigo"] for u in unidades)
    grupos: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for post in posts:
        grupos[(post["autor_cuenta"], post["periodo_iso_semana"])].append(post)
    filas = []
    for (cuenta, semana), propios in sorted(grupos.items(), key=lambda g: g[0]):
        rs = [r for post in propios for r in por_texto[post["codigo"]]]
        atribucion = Counter(r["tipo_atribucion"] for r in rs)
        forias = Counter(r["foria"] for r in rs)
        filas.append(
            {
                "genero": "tuit",
                "autor_cuenta": cuenta,
                "periodo_iso_semana": semana,
                "n_posts": len(propios),
                "n_unidades": sum(n_unidades[post["codigo"]] for post in propios),
                "n_unidades_con_emocion": len({(r["codigo"], r["unidad_idx"]) for r in rs}),
                "n_emociones": len(rs),
                "n_emociones_canonicas": sum(bool(r["emocion_canonica"]) for r in rs),
                "n_autoatribuidas": atribucion["auto_atribucion"],
                "n_heteroatribuidas": atribucion["hetero_atribucion"],
                "n_atribucion_sin_marcar": len(rs)
                - atribucion["auto_atribucion"]
                - atribucion["hetero_atribucion"],
                "n_euforicas": forias["euforico"],
                "n_disforicas": forias["disforico"],
                "n_otra_foria": len(rs) - forias["euforico"] - forias["disforico"],
                "n_juez_cuestionadas": sum(r["juez_estado"] == "cuestionado" for r in rs),
                "n_juez_error": sum(r["juez_estado"] == "error" for r in rs),
                "n_modo_historico": sum(
                    r["clasificacion_existencia"] == "modo_historico" for r in rs
                ),
                "n_estatuto_moderno": sum(
                    r["clasificacion_existencia"] == "estatuto_B1" for r in rs
                ),
                "advertencia": "Distribución de construcciones discursivas; no mide emociones personales ni posicionamiento político.",
            }
        )
    return filas


def leer_matrices(db_path: Path, genero: str | None = None) -> dict[str, list[dict[str, Any]]]:
    if not db_path.is_file():
        raise ValueError(f"No existe la base: {db_path}")
    uri = db_path.resolve().as_uri() + "?mode=ro"
    con = sqlite3.connect(uri, uri=True)
    try:
        con.row_factory = sqlite3.Row
        present = _tables(con)
        mandatory = {"runs", "discursos", "frases", "emociones"}
        if not mandatory.issubset(present):
            raise ValueError(f"Faltan tablas requeridas: {sorted(mandatory - present)}")
        e_cols = _cols(con, "emociones")
        expected = {"codigo", "frase_idx", "emocion_idx", "tipo_emocion"}
        if not expected.issubset(e_cols):
            raise ValueError("La tabla emociones no cumple los identificadores requeridos")
        run_row = con.execute("SELECT * FROM runs LIMIT 1").fetchone()
        versions = dict(run_row) if run_row else {}
        genre = _genre_run(con, versions, genero)
        docs = _fetch_dicts(con, "discursos")
        units = _fetch_dicts(con, "frases")
        emotions = _fetch_dicts(con, "emociones")
        post_rows = _fetch_dicts(con, "posts") if "posts" in present else []
        profile_rows = (
            _fetch_dicts(con, "autores") if genre == "tuit" and "autores" in present else []
        )
        judge_rows = _fetch_dicts(con, "judgments") if "judgments" in present else []
        issue_rows = (
            _fetch_dicts(con, "validation_issues") if "validation_issues" in present else []
        )
    finally:
        con.close()

    post_by_id = {str(row["post_id"]): row for row in post_rows}
    j_by_key = {(row["codigo"], row["frase_idx"], row["emocion_idx"]): row for row in judge_rows}
    v_by_key: dict[tuple[Any, Any, Any], list[str]] = defaultdict(list)
    for issue in issue_rows:
        key = (issue["codigo"], issue["frase_idx"], issue["emocion_idx"])
        v_by_key[key].append(_text(issue.get("validator_id")))
    doc_index: dict[str, dict[str, Any]] = {}
    for doc in docs:
        code = str(doc["codigo"])
        source = _json(doc.get("input"))
        meta = _json(doc.get("metadata_payload"))
        enunciation = _json(doc.get("enunciation_payload"))
        post = post_by_id.get(code, {})
        author = _text(
            post.get("autor_handle") or source.get("autor_handle") or source.get("autor")
        )
        dt = _text(post.get("fecha") or source.get("fecha"))
        doc_index[code] = {
            "codigo": code,
            "genero": genre,
            "fecha": dt,
            "periodo_iso_semana": _iso_week(dt),
            "autor_cuenta": author,
            "enunciador": _text(enunciation.get("enunciador")),
            "tipo_discursivo": _text(meta.get("tipo_discurso")),
            "titulo": _text(source.get("titulo")),
            "url": _text(post.get("url") or source.get("url")),
        }
    unit_index: dict[tuple[str, int], dict[str, Any]] = {}
    for unit in units:
        code, idx = str(unit["codigo"]), int(unit["unit_idx"])
        if code not in doc_index:
            raise ValueError(f"Unidad sin documento: {code}")
        unit_index[(code, idx)] = {
            **doc_index[code],
            "unidad_idx": idx,
            "texto": _text(unit.get("frase")),
            "n_emociones": 0,
            "n_emociones_normalizadas": 0,
            "n_juez_cuestionadas": 0,
            "n_juez_error": 0,
            "n_alertas_validacion": 0,
            "version_ontologia": _text(versions.get("ontology_version")),
            "version_schema": _text(versions.get("schema_version")),
        }
    rels: list[dict[str, Any]] = []
    for e in emotions:
        code, idx, ei = str(e["codigo"]), int(e["frase_idx"]), int(e["emocion_idx"])
        if (code, idx) not in unit_index:
            raise ValueError(f"Emoción sin unidad: {code}/{idx}/{ei}")
        unit = unit_index[(code, idx)]
        judge = j_by_key.get((code, idx, ei))
        state = _judge(judge) if judge else "sin_dictamen"
        norm = _normalization(e)
        characterization = _json(e.get("caracterizacion_payload"))
        cautions = v_by_key.get((code, idx, ei), [])
        modern = _text(e.get("estatuto_realizacion"))
        old = _text(e.get("modo_existencia")) if not modern else ""
        hypothetic = characterization.get("hipotetica")
        if not isinstance(hypothetic, bool):
            hypothetic = ""  # Histórico/indeterminado, nunca false por omisión.
        rels.append(
            {
                **doc_index[code],
                "unidad_idx": idx,
                "emocion_idx": ei,
                "clave_emocion": f"{code}::{idx}::{ei}",
                "fragmento": unit["texto"],
                "experienciador": _text(e.get("experienciador")),
                "experienciador_marca": _text(e.get("experienciador_marca")),
                "experienciador_canonico": _text(e.get("experienciador_canonico")),
                "fuente": _text(e.get("fuente_inferencia")),
                "fuente_marca": _text(e.get("fuente_marca")),
                "fuente_canonico": _text(e.get("fuente_canonico")),
                "emocion_original": _text(e.get("tipo_emocion")),
                "emocion_canonica": _text(e.get("tipo_emocion_canonico")),
                "normalizacion_estado": norm,
                "foria": _text(characterization.get("foria")),
                "temporalidad": _text(characterization.get("temporalidad")),
                "tipo_atribucion": _text(characterization.get("tipo_atribucion")),
                "estatuto_realizacion": modern,
                "hipotetica": "" if hypothetic == "" else str(hypothetic).lower(),
                "modo_existencia_historico": old,
                "clasificacion_existencia": "estatuto_B1"
                if modern
                else ("modo_historico" if old else "sin_clasificar"),
                "juez_estado": state,
                "n_propuestas_juez": _proposals_count(judge.get("sugerencias")) if judge else 0,
                "n_alertas_validacion": len(cautions),
                "validadores": "|".join(cautions),
                "revision_humana": "no_consultada",  # No reconstruye overlays externos ni valida materializaciones.
                "version_ontologia": unit["version_ontologia"],
                "version_schema": unit["version_schema"],
            }
        )
        unit["n_emociones"] += 1
        unit["n_emociones_normalizadas"] += int(norm == "normalizada")
        unit["n_juez_cuestionadas"] += int(state == "cuestionado")
        unit["n_juez_error"] += int(state == "error")
        unit["n_alertas_validacion"] += len(cautions)
    unit_rows = sorted(unit_index.values(), key=lambda row: (row["codigo"], row["unidad_idx"]))
    rels.sort(key=lambda row: (row["codigo"], row["unidad_idx"], row["emocion_idx"]))
    grouped_units: dict[str, list[dict[str, Any]]] = defaultdict(list)
    grouped_emotions: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for u in unit_rows:
        grouped_units[u["codigo"]].append(u)
    for r in rels:
        grouped_emotions[r["codigo"]].append(r)
    doc_rows = []
    for code in sorted(doc_index):
        us = grouped_units[code]
        rs = grouped_emotions[code]
        doc_rows.append(
            {
                **doc_index[code],
                "n_unidades": len(us),
                "n_unidades_con_emocion": sum(u["n_emociones"] > 0 for u in us),
                "n_emociones": len(rs),
                "n_emociones_normalizadas": sum(
                    r["normalizacion_estado"] == "normalizada" for r in rs
                ),
                "n_emociones_sin_equivalencia": sum(
                    r["normalizacion_estado"] == "sin_equivalencia" for r in rs
                ),
                "n_emociones_sin_normalizacion": sum(
                    r["normalizacion_estado"] == "no_ejecutada" for r in rs
                ),
                "n_juez_cuestionadas": sum(r["juez_estado"] == "cuestionado" for r in rs),
                "n_juez_error": sum(r["juez_estado"] == "error" for r in rs),
                "n_alertas_validacion": sum(r["n_alertas_validacion"] for r in rs),
            }
        )
    account_rows = cuentas_por_semana(doc_rows, unit_rows, rels)
    summary = [
        {
            "indicador": "documentos",
            "cantidad": len(doc_rows),
            "interpretacion": "Documentos analizados",
        },
        {
            "indicador": "unidades",
            "cantidad": len(unit_rows),
            "interpretacion": "Incluye unidades sin detección",
        },
        {
            "indicador": "unidades_con_emocion",
            "cantidad": sum(u["n_emociones"] > 0 for u in unit_rows),
            "interpretacion": "Unidad contada una sola vez",
        },
        {
            "indicador": "simulacros",
            "cantidad": len(rels),
            "interpretacion": "Anotaciones, no estados psicológicos",
        },
        {
            "indicador": "juez_cuestionados",
            "cantidad": sum(r["juez_estado"] == "cuestionado" for r in rels),
            "interpretacion": "Alertas, no errores demostrados",
        },
        {
            "indicador": "sin_equivalencia",
            "cantidad": sum(r["normalizacion_estado"] == "sin_equivalencia" for r in rels),
            "interpretacion": "Sin equivalencia en catálogo",
        },
        {
            "indicador": "modo_historico",
            "cantidad": sum(r["clasificacion_existencia"] == "modo_historico" for r in rels),
            "interpretacion": "No recodificar como B1",
        },
    ]
    return {
        "unidades": unit_rows,
        "relaciones_emocionales": rels,
        "documentos": doc_rows,
        "cuentas_semanas": account_rows,
        "perfiles_publicos": [
            {key: row.get(key) for key in PERFILES}
            for row in sorted(
                profile_rows, key=lambda x: (str(x.get("plataforma")), str(x.get("handle")))
            )
        ],
        "resumen": summary,
    }


# Los temas son términos definidos por la investigadora, no una inferencia de postura.
# Cada unidad puede pertenecer a más de un tema y sus conteos no deben sumarse.


def _normalized(text: Any) -> str:
    value = unicodedata.normalize("NFKD", _text(text).casefold())
    return "".join(ch for ch in value if not unicodedata.combining(ch))


def parsear_temas(definiciones: list[str]) -> dict[str, tuple[str, ...]]:
    """Acepta `tema=expresión,alias` repetible, sin regex inyectada."""
    result: dict[str, tuple[str, ...]] = {}
    for definition in definiciones:
        name, sep, expressions = definition.partition("=")
        name = name.strip()
        terms = tuple(dict.fromkeys(x.strip() for x in expressions.split(",") if x.strip()))
        if not sep or not name or not terms or name in result:
            raise ValueError("Usá --tema 'nombre=expresión,alias' con nombres únicos")
        result[name] = terms
    return result


def temas_en_unidad(text: str, terms: Mapping[str, tuple[str, ...]]) -> list[str]:
    normalized = _normalized(text)
    return [
        name
        for name, variants in terms.items()
        if any(
            re.search(r"(?<!\w)" + re.escape(_normalized(v)) + r"(?!\w)", normalized)
            for v in variants
        )
    ]


def agregados(
    matrices: dict[str, list[dict[str, Any]]],
    temas: Mapping[str, tuple[str, ...]] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Tablas de referentes, coocurrencia temática y cuenta×semana×tema."""
    temas = temas or {}
    units = matrices["unidades"]
    relations = matrices["relaciones_emocionales"]
    by_unit: dict[tuple[str, int], list[str]] = {}
    for unit in units:
        by_unit[(unit["codigo"], unit["unidad_idx"])] = temas_en_unidad(unit["texto"], temas)
    refs: dict[tuple[str, str, str, str], dict[str, Any]] = {}
    for rel in relations:
        for role, raw_field, canon_field in (
            ("experienciador", "experienciador", "experienciador_canonico"),
            ("fuente", "fuente", "fuente_canonico"),
        ):
            raw, canon = rel[raw_field].strip(), rel[canon_field].strip()
            if not raw and not canon:
                continue
            label = canon or raw
            provenance = "canonico" if canon else "texto_no_resuelto"
            key = (role, label, provenance, rel["genero"])
            bucket = refs.setdefault(
                key,
                {
                    "rol": role,
                    "referente": label,
                    "resolucion": provenance,
                    "genero": rel["genero"],
                    "n_relaciones": 0,
                    "_docs": set(),
                    "_units": set(),
                    "_emotions": Counter(),
                    "_judges": 0,
                },
            )
            bucket["n_relaciones"] += 1
            bucket["_docs"].add(rel["codigo"])
            bucket["_units"].add((rel["codigo"], rel["unidad_idx"]))
            bucket["_emotions"][rel["emocion_canonica"] or rel["emocion_original"]] += 1
            bucket["_judges"] += rel["juez_estado"] == "cuestionado"
    reference_rows = []
    for bucket in refs.values():
        reference_rows.append(
            {k: v for k, v in bucket.items() if not k.startswith("_")}
            | {
                "n_documentos": len(bucket["_docs"]),
                "n_unidades": len(bucket["_units"]),
                "emocion_mas_frecuente": bucket["_emotions"].most_common(1)[0][0],
                "n_juez_cuestionadas": bucket["_judges"],
            }
        )
    reference_rows.sort(key=lambda row: (-row["n_relaciones"], row["rol"], row["referente"]))

    # Cada vínculo tema↔unidad es único; las relaciones emocionales son otra unidad.
    topic_buckets: dict[str, dict[str, Any]] = {}
    account_buckets: dict[tuple[str, str, str], dict[str, Any]] = {}
    by_rel: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for rel in relations:
        by_rel[(rel["codigo"], rel["unidad_idx"])].append(rel)
    for unit in units:
        matches = by_unit[(unit["codigo"], unit["unidad_idx"])]
        rels = by_rel.get((unit["codigo"], unit["unidad_idx"]), [])
        for theme in matches:
            bucket = topic_buckets.setdefault(
                theme,
                {
                    "tema": theme,
                    "_documents": set(),
                    "n_unidades": 0,
                    "n_unidades_con_emocion": 0,
                    "n_relaciones": 0,
                    "n_juez_cuestionadas": 0,
                },
            )
            bucket["_documents"].add(unit["codigo"])
            bucket["n_unidades"] += 1
            bucket["n_unidades_con_emocion"] += bool(rels)
            bucket["n_relaciones"] += len(rels)
            bucket["n_juez_cuestionadas"] += sum(r["juez_estado"] == "cuestionado" for r in rels)
            if unit["genero"] != "tuit":
                continue
            key = (unit["autor_cuenta"], unit["periodo_iso_semana"], theme)
            b = account_buckets.setdefault(
                key,
                {
                    "autor_cuenta": key[0],
                    "periodo_iso_semana": key[1],
                    "tema": theme,
                    "_posts": set(),
                    "n_unidades": 0,
                    "n_relaciones": 0,
                    "n_autoatribuidas": 0,
                    "n_heteroatribuidas": 0,
                    "n_juez_cuestionadas": 0,
                },
            )
            b["_posts"].add(unit["codigo"])
            b["n_unidades"] += 1
            b["n_relaciones"] += len(rels)
            b["n_autoatribuidas"] += sum(r["tipo_atribucion"] == "auto_atribucion" for r in rels)
            b["n_heteroatribuidas"] += sum(
                r["tipo_atribucion"] == "hetero_atribucion" for r in rels
            )
            b["n_juez_cuestionadas"] += sum(r["juez_estado"] == "cuestionado" for r in rels)
    topics = [
        {k: v for k, v in bucket.items() if not k.startswith("_")}
        | {"n_documentos": len(bucket["_documents"])}
        for bucket in topic_buckets.values()
    ]
    topics.sort(key=lambda x: (-x["n_unidades"], x["tema"]))
    accounts = [
        {k: v for k, v in b.items() if not k.startswith("_")} | {"n_posts": len(b["_posts"])}
        for b in account_buckets.values()
    ]
    accounts.sort(key=lambda x: (x["autor_cuenta"], x["periodo_iso_semana"], x["tema"]))
    # Se conserva la unidad y el fundamento textual de cada asignación temática.
    assignments = [
        {
            "codigo": u["codigo"],
            "unidad_idx": u["unidad_idx"],
            "tema": theme,
            "texto": u["texto"],
            "fecha": u["fecha"],
            "autor_cuenta": u["autor_cuenta"],
        }
        for u in units
        for theme in by_unit[(u["codigo"], u["unidad_idx"])]
    ]
    return {
        "referentes_roles": reference_rows,
        "temas": topics,
        "cuentas_temas_semanas": accounts,
        "asignaciones_temas": assignments,
    }


REFS = (
    "rol",
    "referente",
    "resolucion",
    "genero",
    "n_relaciones",
    "n_documentos",
    "n_unidades",
    "emocion_mas_frecuente",
    "n_juez_cuestionadas",
)
TEMAS = (
    "tema",
    "n_documentos",
    "n_unidades",
    "n_unidades_con_emocion",
    "n_relaciones",
    "n_juez_cuestionadas",
)
CUENTAS_TEMAS = (
    "autor_cuenta",
    "periodo_iso_semana",
    "tema",
    "n_posts",
    "n_unidades",
    "n_relaciones",
    "n_autoatribuidas",
    "n_heteroatribuidas",
    "n_juez_cuestionadas",
)
ASIGNACIONES = ("codigo", "unidad_idx", "tema", "texto", "fecha", "autor_cuenta")

COLUMNS = {
    "unidades": UNIDADES,
    "relaciones_emocionales": RELACIONES,
    "documentos": DOCUMENTOS,
    "cuentas_semanas": CUENTAS,
    "perfiles_publicos": PERFILES,
    "resumen": RESUMEN,
    "referentes_roles": REFS,
    "temas": TEMAS,
    "cuentas_temas_semanas": CUENTAS_TEMAS,
    "asignaciones_temas": ASIGNACIONES,
}


def analizar(
    db_path: Path, genero: str | None = None, temas: Mapping[str, tuple[str, ...]] | None = None
) -> dict[str, list[dict[str, Any]]]:
    core = leer_matrices(db_path, genero)
    return core | agregados(core, temas)


def exportar(
    db_path: Path,
    out: Path,
    genero: str | None = None,
    temas: Mapping[str, tuple[str, ...]] | None = None,
) -> dict[str, int]:
    """Exporta a carpeta nueva/vacía; SQLite siempre read-only."""
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise ValueError(f"La carpeta de salida no está vacía: {out}")
    matrices = analizar(db_path, genero, temas)
    out.mkdir(parents=True, exist_ok=True)
    for name, rows in matrices.items():
        _write(out, name + ".csv", COLUMNS[name], rows)
    return {row["indicador"]: row["cantidad"] for row in matrices["resumen"]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True, help="SQLite de un run (solo lectura)")
    parser.add_argument("--out", type=Path, required=True, help="Directorio vacío de exportación")
    parser.add_argument(
        "--genero",
        choices=("tuit", "discurso_presidencial", "articulo_periodistico"),
        help="Solo necesario en SQLite históricas sin snapshot de género",
    )
    parser.add_argument(
        "--tema",
        action="append",
        default=[],
        metavar="NOMBRE=EXPRESIÓN,ALIAS",
        help="Expresiones textuales explícitas, repetible; no infiere posición política",
    )
    args = parser.parse_args()
    counts = exportar(args.db, args.out, args.genero, parsear_temas(args.tema))
    for key, val in counts.items():
        print(f"{key}: {val}")
    print(f"Análisis exportado en: {args.out}")


if __name__ == "__main__":
    main()
