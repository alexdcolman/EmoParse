"""Comparaciones descriptivas entre corridas de EmoParse, sin llamadas LLM.

El cotejo por unidad solo corresponde a textos exactamente iguales de un mismo
identificador documental y género. Las muestras diferentes se informan separadas.
"""

from __future__ import annotations

import argparse
import csv
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path
from typing import Any

from emoparse.analysis.investigacion import analizar, parsear_temas


@dataclass(frozen=True)
class Corrida:
    nombre: str
    db: Path
    genero: str | None = None


COLUMNAS: dict[str, tuple[str, ...]] = {
    "corridas": (
        "corrida",
        "genero",
        "base",
        "documentos",
        "unidades",
        "unidades_con_emocion",
        "relaciones",
        "normalizadas",
        "juez_cuestionadas",
        "juez_error",
        "fecha_minima",
        "fecha_maxima",
        "version_ontologia",
        "version_schema",
        "tasa_unidades_con_emocion",
        "tasa_normalizacion",
    ),
    "cuentas_periodos": (
        "corrida",
        "genero",
        "cuenta",
        "semana",
        "posts_analizados",
        "unidades",
        "unidades_con_emocion",
        "relaciones",
        "normalizadas",
        "autoatribuidas",
        "heteroatribuidas",
        "juez_cuestionadas",
        "tasa_unidades_con_emocion",
        "relaciones_por_post",
        "cobertura",
    ),
    "cuentas_temas_periodos": (
        "corrida",
        "genero",
        "cuenta",
        "semana",
        "tema",
        "posts_tema",
        "unidades_tema",
        "relaciones_tema",
        "autoatribuidas",
        "heteroatribuidas",
    ),
    "emociones_periodos": (
        "corrida",
        "genero",
        "cuenta",
        "semana",
        "emocion",
        "normalizacion",
        "atribucion",
        "n_relaciones",
        "n_unidades_distintas",
        "n_documentos_distintos",
    ),
    "pares_corridas": (
        "corrida_a",
        "corrida_b",
        "genero_a",
        "genero_b",
        "unidades_a",
        "unidades_b",
        "identificadores_compartidos",
        "textos_identicos",
        "textos_distintos",
        "solo_a",
        "solo_b",
        "misma_cobertura_textual",
        "acuerdo_presencia_emocion",
        "diferencias_cantidad_relaciones",
        "advertencia",
    ),
    "cotejo_unidades": (
        "corrida_a",
        "corrida_b",
        "genero",
        "identificador",
        "unidad_idx",
        "codigo_a",
        "codigo_b",
        "texto",
        "relaciones_a",
        "relaciones_b",
        "presencia_igual",
        "cantidad_igual",
        "normalizadas_a",
        "normalizadas_b",
        "juez_cuestionadas_a",
        "juez_cuestionadas_b",
        "comparacion",
    ),
}


def _ratio(numerator: int, denominator: int) -> str:
    return f"{numerator / denominator:.6f}" if denominator else ""


def _key(unit: Mapping[str, Any]) -> tuple[str, str, int]:
    # Para tuits con URI, la URL es estable entre bases aun si cambia el código
    # interno. En los demás casos, el código solo permite comparar dentro del
    # mismo corpus identificado explícitamente por el código conservado.
    identity = str((unit.get("url") if unit["genero"] == "tuit" else "") or unit["codigo"]).strip()
    return (str(unit["genero"]), identity, int(unit["unidad_idx"]))


def _index(units: list[dict[str, Any]]) -> dict[tuple[str, str, int], dict[str, Any]]:
    indexed: dict[tuple[str, str, int], dict[str, Any]] = {}
    for unit in units:
        key = _key(unit)
        if key in indexed:
            raise ValueError(f"Identificador ambiguo en una corrida: {key}")
        indexed[key] = unit
    return indexed


def comparar(
    corridas: Sequence[Corrida],
    temas: Mapping[str, tuple[str, ...]] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Lee 2–8 SQLite en modo solo lectura y devuelve tablas exportables."""
    if not 2 <= len(corridas) <= 8:
        raise ValueError("Se requieren entre dos y ocho corridas")
    names = [c.nombre.strip() for c in corridas]
    if any(not n or any(ch in n for ch in "\r\n") for n in names) or len(set(names)) != len(names):
        raise ValueError("Los nombres de las corridas deben ser únicos y no vacíos")
    matrices = {c.nombre: analizar(c.db, genero=c.genero, temas=temas) for c in corridas}
    out: dict[str, list[dict[str, Any]]] = {name: [] for name in COLUMNAS}
    indexed: dict[str, dict[tuple[str, str, int], dict[str, Any]]] = {}
    genres: dict[str, str] = {}
    for c in corridas:
        name, data = c.nombre, matrices[c.nombre]
        units, relations, docs = (
            data["unidades"],
            data["relaciones_emocionales"],
            data["documentos"],
        )
        if not units:
            raise ValueError(f"La corrida {name} no contiene unidades de análisis")
        genres[name] = str(units[0]["genero"])
        if any(u["genero"] != genres[name] for u in units):
            raise ValueError(f"La corrida {name} contiene géneros mezclados")
        indexed[name] = _index(units)
        dates = sorted(str(u["fecha"])[:10] for u in units if str(u["fecha"]).strip())
        normalized = sum(r["normalizacion_estado"] == "normalizada" for r in relations)
        n_with = sum(int(u["n_emociones"] > 0) for u in units)
        out["corridas"].append(
            {
                "corrida": name,
                "genero": genres[name],
                "base": str(c.db),
                "documentos": len(docs),
                "unidades": len(units),
                "unidades_con_emocion": n_with,
                "relaciones": len(relations),
                "normalizadas": normalized,
                "juez_cuestionadas": sum(r["juez_estado"] == "cuestionado" for r in relations),
                "juez_error": sum(r["juez_estado"] == "error" for r in relations),
                "fecha_minima": dates[0] if dates else "",
                "fecha_maxima": dates[-1] if dates else "",
                "version_ontologia": units[0]["version_ontologia"],
                "version_schema": units[0]["version_schema"],
                "tasa_unidades_con_emocion": _ratio(n_with, len(units)),
                "tasa_normalizacion": _ratio(normalized, len(relations)),
            }
        )
        for row in data["cuentas_semanas"]:
            out["cuentas_periodos"].append(
                {
                    "corrida": name,
                    "genero": genres[name],
                    "cuenta": row["autor_cuenta"],
                    "semana": row["periodo_iso_semana"],
                    "posts_analizados": row["n_posts"],
                    "unidades": row["n_unidades"],
                    "unidades_con_emocion": row["n_unidades_con_emocion"],
                    "relaciones": row["n_emociones"],
                    "normalizadas": row["n_emociones_canonicas"],
                    "autoatribuidas": row["n_autoatribuidas"],
                    "heteroatribuidas": row["n_heteroatribuidas"],
                    "juez_cuestionadas": row["n_juez_cuestionadas"],
                    "tasa_unidades_con_emocion": _ratio(
                        row["n_unidades_con_emocion"], row["n_unidades"]
                    ),
                    "relaciones_por_post": _ratio(row["n_emociones"], row["n_posts"]),
                    "cobertura": "solo_publicaciones_incluidas_en_run",
                }
            )
        for row in data["cuentas_temas_semanas"]:
            out["cuentas_temas_periodos"].append(
                {
                    "corrida": name,
                    "genero": genres[name],
                    "cuenta": row["autor_cuenta"],
                    "semana": row["periodo_iso_semana"],
                    "tema": row["tema"],
                    "posts_tema": row["n_posts"],
                    "unidades_tema": row["n_unidades"],
                    "relaciones_tema": row["n_relaciones"],
                    "autoatribuidas": row["n_autoatribuidas"],
                    "heteroatribuidas": row["n_heteroatribuidas"],
                }
            )
        bucket: dict[tuple[str, str, str, str, str], dict[str, Any]] = {}
        for r in relations:
            canonical = str(r["emocion_canonica"])
            original = str(r["emocion_original"])
            emotion = canonical or original
            key = (
                str(r["autor_cuenta"]),
                str(r["periodo_iso_semana"]),
                emotion,
                str(r["normalizacion_estado"]),
                str(r["tipo_atribucion"]),
            )
            item = bucket.setdefault(key, {"rel": 0, "units": set(), "docs": set()})
            item["rel"] += 1
            item["units"].add((r["codigo"], r["unidad_idx"]))
            item["docs"].add(r["codigo"])
        for (account, week, emotion, norm, attrib), b in sorted(bucket.items()):
            out["emociones_periodos"].append(
                {
                    "corrida": name,
                    "genero": genres[name],
                    "cuenta": account,
                    "semana": week,
                    "emocion": emotion,
                    "normalizacion": norm,
                    "atribucion": attrib,
                    "n_relaciones": b["rel"],
                    "n_unidades_distintas": len(b["units"]),
                    "n_documentos_distintos": len(b["docs"]),
                }
            )

    for a, b in combinations(names, 2):
        ia, ib = indexed[a], indexed[b]
        ka, kb = set(ia), set(ib)
        both = ka & kb
        common = {k for k in both if ia[k]["texto"] == ib[k]["texto"]}
        different = both - common
        same_presence = 0
        diff_counts = 0
        for k in sorted(common):
            ua, ub = ia[k], ib[k]
            ea, eb = int(ua["n_emociones"]), int(ub["n_emociones"])
            present_equal = (ea > 0) == (eb > 0)
            same_presence += present_equal
            diff_counts += ea != eb
            out["cotejo_unidades"].append(
                {
                    "corrida_a": a,
                    "corrida_b": b,
                    "genero": k[0],
                    "identificador": k[1],
                    "unidad_idx": k[2],
                    "codigo_a": ua["codigo"],
                    "codigo_b": ub["codigo"],
                    "texto": ua["texto"],
                    "relaciones_a": ea,
                    "relaciones_b": eb,
                    "presencia_igual": str(present_equal).lower(),
                    "cantidad_igual": str(ea == eb).lower(),
                    "normalizadas_a": ua["n_emociones_normalizadas"],
                    "normalizadas_b": ub["n_emociones_normalizadas"],
                    "juez_cuestionadas_a": ua["n_juez_cuestionadas"],
                    "juez_cuestionadas_b": ub["n_juez_cuestionadas"],
                    "comparacion": "misma_unidad_y_texto",
                }
            )
        fully_comparable = ka == kb and not different
        out["pares_corridas"].append(
            {
                "corrida_a": a,
                "corrida_b": b,
                "genero_a": genres[a],
                "genero_b": genres[b],
                "unidades_a": len(ka),
                "unidades_b": len(kb),
                "identificadores_compartidos": len(both),
                "textos_identicos": len(common),
                "textos_distintos": len(different),
                "solo_a": len(ka - kb),
                "solo_b": len(kb - ka),
                "misma_cobertura_textual": str(fully_comparable).lower(),
                "acuerdo_presencia_emocion": _ratio(same_presence, len(common)),
                "diferencias_cantidad_relaciones": diff_counts,
                "advertencia": (
                    "Corpus de texto idéntico: cotejo descriptivo entre inferencias; "
                    "acuerdo sin gold standard."
                    if fully_comparable
                    else "Conjuntos distintos o textos modificados: interpretar por separado los "
                    "denominadores y revisar solapamientos antes de comparar inferencias."
                ),
            }
        )
    return out


def exportar_comparacion(
    corridas: Sequence[Corrida],
    carpeta: Path,
    temas: Mapping[str, tuple[str, ...]] | None = None,
) -> dict[str, int]:
    """Exporta exclusivamente a una carpeta nueva o vacía, sin modificar SQLite."""
    if carpeta.exists() and (not carpeta.is_dir() or any(carpeta.iterdir())):
        raise ValueError(f"La carpeta de salida no está vacía: {carpeta}")
    result = comparar(corridas, temas)
    carpeta.mkdir(parents=True, exist_ok=True)
    for filename, header in COLUMNAS.items():
        with (carpeta / (filename + ".csv")).open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=header, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(result[filename])
    return {name: len(rows) for name, rows in result.items()}


def parsear_corrida(value: str) -> Corrida:
    name, sep, path = value.partition("=")
    if not sep or not name.strip() or not path.strip():
        raise ValueError("Cada --corrida debe ser NOMBRE=/ruta/archivo.sqlite")
    return Corrida(nombre=name.strip(), db=Path(path.strip()).expanduser())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corrida", action="append", required=True, metavar="NOMBRE=SQLITE")
    parser.add_argument("--out", type=Path, required=True, help="Carpeta nueva o vacía")
    parser.add_argument("--tema", action="append", default=[], metavar="NOMBRE=EXPRESIÓN,ALIAS")
    args = parser.parse_args()
    results = exportar_comparacion(
        [parsear_corrida(v) for v in args.corrida], args.out, parsear_temas(args.tema)
    )
    for key, count in results.items():
        print(f"{key}: {count}")
    print(f"Tablas escritas en {args.out}")


if __name__ == "__main__":
    main()
