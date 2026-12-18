"""C9: citas, marcas emocionales y revisión de voces en artículos periodísticos.

El detector solo ubica fragmentos entre comillas y marcas literales. La identidad
que enuncia una emoción requiere revisión humana; no se deduce del experienciador
ni de la mera aparición de comillas.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sqlite3
import tempfile
from collections import defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from emoparse.analysis.investigacion import leer_matrices

CONTRATO = "C9-1"
CLASES = {"redaccion", "cita_directa", "discurso_referido", "indeterminada"}
DECISIONES = {"pendiente", "validar", "rechazar"}
COMILLAS = re.compile(r"“([^”\n]+)”|«([^»\n]+)»|\"([^\"\n]+)\"")

CITAS = (
    "codigo",
    "unidad_idx",
    "cita_idx",
    "inicio",
    "fin",
    "delimitador",
    "cita_literal",
    "texto_unidad",
    "autor_declarado",
    "enunciador_anotado",
    "medio",
    "titulo",
    "url",
)
ATRIBUCIONES = (
    "clave",
    "codigo",
    "unidad_idx",
    "emocion_idx",
    "huella_unidad",
    "texto_unidad",
    "titulo",
    "url",
    "medio",
    "autor_declarado",
    "enunciador_anotado",
    "emocion",
    "emocion_canonica",
    "experienciador",
    "marca_experienciador",
    "fuente",
    "marca_fuente",
    "tipo_atribucion_emocional",
    "estado_juez",
    "zona_marca",
    "citas_coincidentes",
    "n_citas_unidad",
    "revision_estado",
    "voz_clase_revisada",
    "voz_nombre_revisada",
    "evidencia_voz_revisada",
    "nota_revision",
)
REVISIONES = (
    "clave",
    "huella_unidad",
    "decision",
    "voz_clase",
    "voz_nombre",
    "evidencia_voz",
    "nota",
)
DOCUMENTOS = (
    "codigo",
    "titulo",
    "url",
    "medio",
    "autor_declarado",
    "enunciador_anotado",
    "unidades",
    "unidades_con_citas",
    "citas_literales",
    "emociones",
    "marcas_emocionales_en_citas",
    "marcas_fuera_de_citas",
    "marcas_no_localizadas",
    "voces_validadas",
    "emociones_rechazadas_para_voz",
    "voces_pendientes",
)
VOCES = (
    "medio",
    "autor_declarado",
    "voz_clase",
    "voz_nombre",
    "emocion",
    "n_relaciones",
    "n_unidades",
    "n_documentos",
    "base_recuento",
)
COBERTURA = ("indicador", "cantidad", "interpretacion")
TABLAS = {
    "citas": CITAS,
    "atribuciones": ATRIBUCIONES,
    "revisiones": REVISIONES,
    "documentos": DOCUMENTOS,
    "voces_validadas": VOCES,
    "cobertura": COBERTURA,
}


def _text(value: Any) -> str:
    return "" if value is None else str(value)


def _dict(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if not isinstance(value, str):
        return {}
    try:
        data = json.loads(value)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _metadata(db: Path) -> dict[str, dict[str, str]]:
    if not db.is_file():
        raise ValueError(f"La base no existe: {db}")
    con = sqlite3.connect(db.resolve().as_uri() + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        tables = {
            str(row[0]) for row in con.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        if not {"runs", "discursos"}.issubset(tables):
            raise ValueError("La SQLite no contiene runs y discursos")
        row = con.execute("SELECT config FROM runs LIMIT 1").fetchone()
        config = _dict(row["config"]) if row else {}
        genre = config.get("_emoparse", {}).get("genre", {}).get("genre_id")
        if genre and genre != "articulo_periodistico":
            raise ValueError("C9 está reservado a artículos periodísticos")
        if genre is None and "posts" in tables:
            if con.execute("SELECT EXISTS(SELECT 1 FROM posts LIMIT 1)").fetchone()[0]:
                raise ValueError("La SQLite contiene publicaciones tipo tuit, no artículos")
        records = {}
        for row in con.execute("SELECT codigo, input FROM discursos"):
            source = _dict(row["input"])
            authors = source.get("autoria")
            if isinstance(authors, list):
                author = "; ".join(str(x) for x in authors if isinstance(x, str) and x.strip())
            elif isinstance(authors, str):
                author = authors.strip()
            else:
                author = ""
            records[str(row["codigo"])] = {
                "autor_declarado": author,
                "medio": _text(source.get("medio") or source.get("fuente")),
            }
        return records
    finally:
        con.close()


def detectar_citas(texto: str) -> list[dict[str, Any]]:
    """Solo fragmentos con delimitadores completos; índices Unicode de la unidad."""
    result = []
    for idx, match in enumerate(COMILLAS.finditer(texto)):
        group = next(g for g in (1, 2, 3) if match.group(g) is not None)
        start, end = match.span(group)
        result.append(
            {
                "cita_idx": idx,
                "inicio": start,
                "fin": end,
                "delimitador": {1: "curvas", 2: "angulares", 3: "rectas"}[group],
                "cita_literal": match.group(group),
            }
        )
    return result


def localizar_marca(texto: str, marca: str, citas: Sequence[Mapping[str, Any]]) -> tuple[str, str]:
    """Ubicación literal, sin atribuir una voz ni interpretar emociones."""
    if not marca:
        return "sin_marca", ""
    positions = [m.span() for m in re.finditer(re.escape(marca), texto)]
    if not positions:
        return "marca_no_localizada", ""
    inside: set[int] = set()
    outside = False
    cross = False
    for start, end in positions:
        matches = [
            int(q["cita_idx"]) for q in citas if start >= int(q["inicio"]) and end <= int(q["fin"])
        ]
        if matches:
            inside.update(matches)
        elif any(start < int(q["fin"]) and end > int(q["inicio"]) for q in citas):
            cross = True
        else:
            outside = True
    if cross or (inside and outside):
        state = "ambigua"
    elif inside:
        state = "en_cita_literal"
    else:
        state = "fuera_de_cita"
    return state, ";".join(map(str, sorted(inside)))


def _review_template(rows: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
    return [
        {
            "clave": _text(row["clave"]),
            "huella_unidad": _text(row["huella_unidad"]),
            "decision": "pendiente",
            "voz_clase": "",
            "voz_nombre": "",
            "evidencia_voz": "",
            "nota": "",
        }
        for row in rows
    ]


def aplicar_revisiones(
    atribuciones: list[dict[str, Any]],
    revisiones: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    """Valida cobertura y huellas: nunca aplica revisiones a unidades distintas."""
    indexed = {str(r["clave"]): r for r in atribuciones}
    if len(indexed) != len(atribuciones):
        raise ValueError("Claves de relación emocional duplicadas")
    if len(revisiones) != len(indexed):
        raise ValueError("La revisión debe contener una fila por relación emocional")
    observed: set[str] = set()
    merged = []
    for review in revisiones:
        if set(REVISIONES) - review.keys():
            raise ValueError("Columnas incompletas en el CSV de revisión C9")
        key = _text(review["clave"])
        if key not in indexed or key in observed:
            raise ValueError("Claves de revisión desconocidas o repetidas")
        observed.add(key)
        original = indexed[key]
        if _text(review["huella_unidad"]) != original["huella_unidad"]:
            raise ValueError("La revisión refiere a una versión distinta del texto")
        decision = _text(review["decision"]).strip() or "pendiente"
        if decision not in DECISIONES:
            raise ValueError(f"Decisión de revisión inválida: {decision}")
        cls = _text(review["voz_clase"]).strip()
        name = _text(review["voz_nombre"]).strip()
        evidence = _text(review["evidencia_voz"]).strip()
        if decision == "validar":
            if cls not in CLASES:
                raise ValueError(f"Clase de voz inválida para {key}")
            if cls != "indeterminada" and not name:
                raise ValueError(f"Falta responsable de la voz para {key}")
            if not evidence or evidence not in original["texto_unidad"]:
                raise ValueError(f"Evidencia de voz ausente del texto en {key}")
            if cls == "cita_directa":
                quotes = detectar_citas(original["texto_unidad"])
                if not any(evidence in quote["cita_literal"] for quote in quotes):
                    raise ValueError(
                        f"La evidencia de cita directa debe estar entre comillas: {key}"
                    )
        elif cls or name or evidence:
            raise ValueError(f"Los campos de voz requieren decisión 'validar': {key}")
        merged.append(
            original
            | {
                "revision_estado": {
                    "pendiente": "pendiente",
                    "validar": "validada",
                    "rechazar": "rechazada",
                }[decision],
                "voz_clase_revisada": cls if decision == "validar" else "",
                "voz_nombre_revisada": name if decision == "validar" else "",
                "evidencia_voz_revisada": evidence if decision == "validar" else "",
                "nota_revision": _text(review["nota"]),
            }
        )
    return sorted(
        merged,
        key=lambda row: (str(row["codigo"]), int(row["unidad_idx"]), int(row["emocion_idx"])),
    )


def _read_csv(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8-sig") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None or set(REVISIONES) - set(reader.fieldnames):
            raise ValueError("El CSV C9 debe tener todas las columnas de revisión")
        return list(reader)


def analizar_voces(
    db: Path,
    *,
    revisiones: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Análisis solo lectura de un corpus periodístico; posible overlay externo."""
    source = _metadata(db)
    matrices = leer_matrices(db, genero="articulo_periodistico")
    units = matrices["unidades"]
    relations = matrices["relaciones_emocionales"]
    unit_index = {(str(u["codigo"]), int(u["unidad_idx"])): u for u in units}
    quotes = []
    by_unit_quotes = {}
    for unit in units:
        code, idx = str(unit["codigo"]), int(unit["unidad_idx"])
        found = detectar_citas(str(unit["texto"]))
        by_unit_quotes[(code, idx)] = found
        common = {
            "codigo": code,
            "unidad_idx": idx,
            "texto_unidad": unit["texto"],
            "autor_declarado": source[code]["autor_declarado"],
            "enunciador_anotado": unit["enunciador"],
            "medio": source[code]["medio"],
            "titulo": unit["titulo"],
            "url": unit["url"],
        }
        quotes.extend(common | q for q in found)
    attrs = []
    for rel in relations:
        code, idx, ei = str(rel["codigo"]), int(rel["unidad_idx"]), int(rel["emocion_idx"])
        unit = unit_index[(code, idx)]
        text = str(unit["texto"])
        zone, quote_ids = localizar_marca(
            text, str(rel["experienciador_marca"]), by_unit_quotes[(code, idx)]
        )
        attrs.append(
            {
                "clave": f"{code}::{idx}::{ei}",
                "codigo": code,
                "unidad_idx": idx,
                "emocion_idx": ei,
                "huella_unidad": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                "texto_unidad": text,
                "titulo": unit["titulo"],
                "url": unit["url"],
                "medio": source[code]["medio"],
                "autor_declarado": source[code]["autor_declarado"],
                "enunciador_anotado": unit["enunciador"],
                "emocion": rel["emocion_original"],
                "emocion_canonica": rel["emocion_canonica"],
                "experienciador": rel["experienciador"],
                "marca_experienciador": rel["experienciador_marca"],
                "fuente": rel["fuente"],
                "marca_fuente": rel["fuente_marca"],
                "tipo_atribucion_emocional": rel["tipo_atribucion"],
                "estado_juez": rel["juez_estado"],
                "zona_marca": zone,
                "citas_coincidentes": quote_ids,
                "n_citas_unidad": len(by_unit_quotes[(code, idx)]),
                "revision_estado": "pendiente",
                "voz_clase_revisada": "",
                "voz_nombre_revisada": "",
                "evidencia_voz_revisada": "",
                "nota_revision": "",
            }
        )
    attrs.sort(key=lambda r: (str(r["codigo"]), int(r["unidad_idx"]), int(r["emocion_idx"])))
    template = _review_template(attrs)
    if revisiones is not None:
        attrs = aplicar_revisiones(attrs, revisiones)
        template = [
            {field: _text(review.get(field, "")) for field in REVISIONES} for review in revisiones
        ]
    docunits: dict[str, list[dict[str, Any]]] = defaultdict(list)
    docattrs: dict[str, list[dict[str, Any]]] = defaultdict(list)
    docquotes: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in units:
        docunits[str(row["codigo"])].append(row)
    for row in attrs:
        docattrs[str(row["codigo"])].append(row)
    for row in quotes:
        docquotes[str(row["codigo"])].append(row)
    docrows = []
    for code, doc_units in sorted(docunits.items()):
        first = doc_units[0]
        rows = docattrs[code]
        quoted = docquotes[code]
        docrows.append(
            {
                "codigo": code,
                "titulo": first["titulo"],
                "url": first["url"],
                "medio": source[code]["medio"],
                "autor_declarado": source[code]["autor_declarado"],
                "enunciador_anotado": first["enunciador"],
                "unidades": len(doc_units),
                "unidades_con_citas": len({int(q["unidad_idx"]) for q in quoted}),
                "citas_literales": len(quoted),
                "emociones": len(rows),
                "marcas_emocionales_en_citas": sum(
                    r["zona_marca"] == "en_cita_literal" for r in rows
                ),
                "marcas_fuera_de_citas": sum(r["zona_marca"] == "fuera_de_cita" for r in rows),
                "marcas_no_localizadas": sum(
                    r["zona_marca"] in {"marca_no_localizada", "sin_marca", "ambigua"} for r in rows
                ),
                "voces_validadas": sum(r["revision_estado"] == "validada" for r in rows),
                "emociones_rechazadas_para_voz": sum(
                    r["revision_estado"] == "rechazada" for r in rows
                ),
                "voces_pendientes": sum(r["revision_estado"] == "pendiente" for r in rows),
            }
        )
    groups: dict[tuple[str, ...], list[dict[str, Any]]] = defaultdict(list)
    for row in attrs:
        if row["revision_estado"] != "validada":
            continue
        groupkey = tuple(
            str(row[k])
            for k in (
                "medio",
                "autor_declarado",
                "voz_clase_revisada",
                "voz_nombre_revisada",
                "emocion",
            )
        )
        groups[groupkey].append(row)
    voiced = []
    for (outlet, author, cls, name, emotion), rows in sorted(groups.items()):
        voiced.append(
            {
                "medio": outlet,
                "autor_declarado": author,
                "voz_clase": cls,
                "voz_nombre": name,
                "emocion": emotion,
                "n_relaciones": len(rows),
                "n_unidades": len({(r["codigo"], r["unidad_idx"]) for r in rows}),
                "n_documentos": len({r["codigo"] for r in rows}),
                "base_recuento": "solo_voces_validadas_por_revision_humana",
            }
        )
    coverage = [
        {
            "indicador": "documentos",
            "cantidad": len(docrows),
            "interpretacion": "Artículos con unidades analizadas",
        },
        {
            "indicador": "unidades",
            "cantidad": len(units),
            "interpretacion": "Todas las unidades, incluidas las que no contienen emoción",
        },
        {
            "indicador": "citas_delimitadas",
            "cantidad": len(quotes),
            "interpretacion": "Fragmentos con comillas completas; ubicación literal",
        },
        {
            "indicador": "relaciones_emocionales",
            "cantidad": len(attrs),
            "interpretacion": "Anotaciones del pipeline, aún no validadas semánticamente",
        },
        {
            "indicador": "marcas_en_cita",
            "cantidad": sum(r["zona_marca"] == "en_cita_literal" for r in attrs),
            "interpretacion": "Ubicación de marca; no identifica responsable de la voz",
        },
        {
            "indicador": "voces_validadas",
            "cantidad": sum(r["revision_estado"] == "validada" for r in attrs),
            "interpretacion": "Exclusivamente decisiones humanas externas",
        },
        {
            "indicador": "voces_rechazadas",
            "cantidad": sum(r["revision_estado"] == "rechazada" for r in attrs),
            "interpretacion": "Revisión humana negativa respecto de la atribución de voz",
        },
        {
            "indicador": "voces_pendientes",
            "cantidad": sum(r["revision_estado"] == "pendiente" for r in attrs),
            "interpretacion": "No equivale a ausencia de voz ni error confirmado",
        },
    ]
    return {
        "citas": quotes,
        "atribuciones": attrs,
        "revisiones": template,
        "documentos": docrows,
        "voces_validadas": voiced,
        "cobertura": coverage,
    }


def exportar_voces(db: Path, out: Path, *, revision: Path | None = None) -> dict[str, int]:
    """Exporta en directorio nuevo, de manera atómica; fuentes siempre solo lectura."""
    if out.exists():
        raise ValueError("La carpeta de salida ya existe")
    source_reviews = _read_csv(revision) if revision is not None else None
    result = analizar_voces(db, revisiones=source_reviews)
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="c9_tmp_", dir=out.parent) as folder_str:
        folder = Path(folder_str)
        for table, fields in TABLAS.items():
            with (folder / (table + ".csv")).open("w", encoding="utf-8", newline="") as file:
                writer = csv.DictWriter(file, fieldnames=fields, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(result[table])
        (folder / "manifest.json").write_text(
            json.dumps(
                {
                    "contrato": CONTRATO,
                    "origen_sqlite": str(db.resolve()),
                    "revision_externa": str(revision.resolve()) if revision else None,
                    "tablas": {key: len(val) for key, val in result.items()},
                    "metodo": "ubicacion_de_comillas_y_marcas_literales; voces_solo_revisadas",
                },
                indent=2,
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )
        os.rename(folder, out)
    return {key: len(val) for key, val in result.items()}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--db", required=True, type=Path, help="SQLite periodística de EmoParse, solo lectura"
    )
    parser.add_argument("--out", required=True, type=Path, help="Nueva carpeta de exportación")
    parser.add_argument("--revision", type=Path, help="CSV C9 de revisiones humanas, opcional")
    args = parser.parse_args()
    print(
        json.dumps(
            exportar_voces(args.db, args.out, revision=args.revision), ensure_ascii=False, indent=2
        )
    )


if __name__ == "__main__":
    main()
