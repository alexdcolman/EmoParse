"""C11: cotejo de dos revisiones C10 asistidas y adjudicación explícita.

Lee archivos CSV externos y conserva la independencia del golden v2.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from datetime import date
from pathlib import Path
from typing import Any

from emoparse.analysis.revision_transversal import MUESTRA, REVISIONES, cotejar_revision

CONTRATO = "C11-1"
ESTADOS = {"pendiente", "si", "no", "no_evaluable"}
ADJUDICACIONES = (
    "clave",
    "huella_unidad",
    "decision_final",
    "emociones_finales_json",
    "adjudicador",
    "fecha_adjudicacion",
    "nota_adjudicacion",
)
COTEJO = (
    "clave",
    "huella_unidad",
    "corrida",
    "genero",
    "codigo",
    "unidad_idx",
    "estrato",
    "decision_a",
    "decision_b",
    "anotador_a",
    "anotador_b",
    "estado_acuerdo",
    "comparacion_presencia",
    "tipos_a_json",
    "tipos_b_json",
    "decision_final",
    "adjudicador",
    "fecha_adjudicacion",
    "nota_adjudicacion",
    "estado_adjudicacion",
)
RESUMEN = (
    "corrida",
    "genero",
    "estrato",
    "unidades",
    "dos_revisiones_evaluables",
    "sin_par_comparable",
    "no_evaluables",
    "acuerdos_presencia",
    "desacuerdos_presencia",
    "acuerdos_configuracion_literal",
    "diferencias_configuracion_literal",
    "acuerdos_sin_emocion",
    "tasa_acuerdo_presencia",
    "adjudicaciones_resueltas",
    "base_comparacion",
)


def _s(value: Any) -> str:
    return "" if value is None else str(value)


def _leer(path: Path, cols: Sequence[str]) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None or set(cols) - set(reader.fieldnames):
            raise ValueError(f"Faltan columnas obligatorias en {path.name}")
        return list(reader)


def _escribir(path: Path, columns: Sequence[str], rows: Sequence[Mapping[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _emociones(row: Mapping[str, Any]) -> list[tuple[str, str, str]]:
    if _s(row.get("hay_emocion_humana")) != "si":
        return []
    content = json.loads(_s(row.get("emociones_humanas_json")))
    if not isinstance(content, list):
        raise ValueError("Emociones humanas inválidas")
    return sorted(
        (str(e["tipo"]).strip(), str(e["experienciador"]).strip(), str(e["fuente"]).strip())
        for e in content
    )


def _validar_muestra(muestra: Sequence[Mapping[str, Any]]) -> None:
    keys: set[str] = set()
    for unit in muestra:
        if set(MUESTRA) - set(unit):
            raise ValueError("Muestra C10 sin columnas obligatorias")
        key = _s(unit["clave"])
        if not key or key in keys:
            raise ValueError("Clave ausente o repetida en la muestra")
        keys.add(key)
        if hashlib.sha256(_s(unit["texto"]).encode("utf-8")).hexdigest() != _s(
            unit["huella_unidad"]
        ):
            raise ValueError("La huella del texto no coincide en la muestra")


def plantilla_adjudicacion(muestra: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
    _validar_muestra(muestra)
    return [
        {
            "clave": _s(u["clave"]),
            "huella_unidad": _s(u["huella_unidad"]),
            "decision_final": "pendiente",
            "emociones_finales_json": "",
            "adjudicador": "",
            "fecha_adjudicacion": "",
            "nota_adjudicacion": "",
        }
        for u in muestra
    ]


def _validar_adjudicacion(
    muestra: Sequence[Mapping[str, Any]],
    adjudicaciones: Sequence[Mapping[str, Any]],
) -> dict[str, Mapping[str, Any]]:
    originals = {_s(u["clave"]): u for u in muestra}
    if len(adjudicaciones) != len(originals):
        raise ValueError(
            "La adjudicación debe incluir exactamente todas las unidades de la muestra"
        )
    selected: dict[str, Mapping[str, Any]] = {}
    for row in adjudicaciones:
        if set(ADJUDICACIONES) - set(row):
            raise ValueError("Faltan columnas obligatorias en la adjudicación")
        key = _s(row["clave"])
        if key not in originals or key in selected:
            raise ValueError("Clave de adjudicación desconocida o repetida")
        if _s(row["huella_unidad"]) != _s(originals[key]["huella_unidad"]):
            raise ValueError("La huella del texto no coincide en la adjudicación")
        decision = _s(row["decision_final"]).strip() or "pendiente"
        if decision not in ESTADOS:
            raise ValueError("Decisión final inválida")
        annotation = _s(row["emociones_finales_json"]).strip()
        adjudicador = _s(row["adjudicador"]).strip()
        day = _s(row["fecha_adjudicacion"]).strip()
        if decision in {"si", "no", "no_evaluable"}:
            if not adjudicador or not day:
                raise ValueError("Una adjudicación resuelta requiere adjudicador y fecha")
            try:
                date.fromisoformat(day)
            except ValueError as exc:
                raise ValueError("Fecha de adjudicación inválida") from exc
        elif adjudicador or day:
            raise ValueError("Una adjudicación pendiente no debe tener autor ni fecha")
        if decision == "si":
            try:
                emotions = json.loads(annotation)
            except ValueError as exc:
                raise ValueError("Emociones adjudicadas deben ser JSON") from exc
            if (
                not isinstance(emotions, list)
                or not emotions
                or not all(
                    isinstance(e, dict)
                    and all(
                        isinstance(e.get(field), str) and e[field].strip()
                        for field in ("tipo", "experienciador", "fuente")
                    )
                    for e in emotions
                )
            ):
                raise ValueError("Cada emoción adjudicada requiere tipo, experienciador y fuente")
        elif annotation:
            raise ValueError("Solo la decisión final 'si' admite emociones")
        selected[key] = row
    return selected


def comparar_revisiones(
    muestra: Sequence[Mapping[str, Any]],
    revision_a: Sequence[Mapping[str, Any]],
    revision_b: Sequence[Mapping[str, Any]],
    adjudicaciones: Sequence[Mapping[str, Any]] | None = None,
) -> dict[str, list[dict[str, Any]]]:
    """Coteja presencia y configuración literalmente; nunca calcula verdad semántica."""
    _validar_muestra(muestra)
    cotejar_revision(muestra, revision_a)
    cotejar_revision(muestra, revision_b)
    by_a = {_s(r["clave"]): r for r in revision_a}
    by_b = {_s(r["clave"]): r for r in revision_b}
    by_final = _validar_adjudicacion(
        muestra, adjudicaciones if adjudicaciones is not None else plantilla_adjudicacion(muestra)
    )
    output: list[dict[str, Any]] = []
    counts: dict[tuple[str, str, str], Counter[str]] = defaultdict(Counter)
    for unit in sorted(
        muestra,
        key=lambda u: (_s(u["genero"]), _s(u["corrida"]), _s(u["codigo"]), int(u["unidad_idx"])),
    ):
        key = _s(unit["clave"])
        left, right = by_a[key], by_b[key]
        a, b = _s(left["hay_emocion_humana"]).strip(), _s(right["hay_emocion_humana"]).strip()
        aa, ab = _s(left["anotador"]).strip(), _s(right["anotador"]).strip()
        if a in {"si", "no"} and b in {"si", "no"} and aa.casefold() == ab.casefold():
            raise ValueError("Las dos revisiones evaluables requieren anotadores distintos")
        if "no_evaluable" in {a, b}:
            state, comparison = "no_evaluable", "sin_comparacion"
        elif a not in {"si", "no"} or b not in {"si", "no"}:
            state, comparison = "sin_par_comparable", "sin_comparacion"
        elif a != b:
            state, comparison = "discrepa_presencia", "desacuerdo"
        elif a == "no":
            state, comparison = "coincide_sin_emocion", "acuerdo"
        elif _emociones(left) == _emociones(right):
            state, comparison = "coincide_configuracion_literal", "acuerdo"
        else:
            state, comparison = "difiere_configuracion_literal", "acuerdo"
        final = by_final[key]
        final_decision = _s(final["decision_final"]).strip() or "pendiente"
        if final_decision in {"si", "no", "no_evaluable"} and comparison == "sin_comparacion":
            raise ValueError("No se puede adjudicar una unidad sin dos revisiones evaluables")
        group = (_s(unit["corrida"]), _s(unit["genero"]), _s(unit["estrato"]))
        counts[group][state] += 1
        if final_decision != "pendiente":
            counts[group]["adjudicadas"] += 1
        output.append(
            {
                "clave": key,
                "huella_unidad": _s(unit["huella_unidad"]),
                "corrida": group[0],
                "genero": group[1],
                "codigo": _s(unit["codigo"]),
                "unidad_idx": _s(unit["unidad_idx"]),
                "estrato": group[2],
                "decision_a": a,
                "decision_b": b,
                "anotador_a": aa,
                "anotador_b": ab,
                "estado_acuerdo": state,
                "comparacion_presencia": comparison,
                "tipos_a_json": json.dumps([e[0] for e in _emociones(left)], ensure_ascii=False),
                "tipos_b_json": json.dumps([e[0] for e in _emociones(right)], ensure_ascii=False),
                "decision_final": final_decision,
                "adjudicador": _s(final["adjudicador"]),
                "fecha_adjudicacion": _s(final["fecha_adjudicacion"]),
                "nota_adjudicacion": _s(final["nota_adjudicacion"]),
                "estado_adjudicacion": "resuelta" if final_decision != "pendiente" else "pendiente",
            }
        )
    summary = []
    for (corrida, genero, estrato), c in sorted(counts.items()):
        agreements = sum(
            c[x]
            for x in (
                "coincide_sin_emocion",
                "coincide_configuracion_literal",
                "difiere_configuracion_literal",
            )
        )
        compared = agreements + c["discrepa_presencia"]
        summary.append(
            {
                "corrida": corrida,
                "genero": genero,
                "estrato": estrato,
                "unidades": sum(
                    c[s]
                    for s in (
                        "no_evaluable",
                        "sin_par_comparable",
                        "discrepa_presencia",
                        "coincide_sin_emocion",
                        "coincide_configuracion_literal",
                        "difiere_configuracion_literal",
                    )
                ),
                "dos_revisiones_evaluables": compared,
                "sin_par_comparable": c["sin_par_comparable"],
                "no_evaluables": c["no_evaluable"],
                "acuerdos_presencia": agreements,
                "desacuerdos_presencia": c["discrepa_presencia"],
                "acuerdos_configuracion_literal": c["coincide_configuracion_literal"],
                "diferencias_configuracion_literal": c["difiere_configuracion_literal"],
                "acuerdos_sin_emocion": c["coincide_sin_emocion"],
                "tasa_acuerdo_presencia": f"{agreements / compared:.6f}" if compared else "",
                "adjudicaciones_resueltas": c["adjudicadas"],
                "base_comparacion": "doble revisión asistida y evaluable; muestra C10 estratificada",
            }
        )
    return {"comparacion": output, "resumen": summary}


def exportar_acuerdo(
    muestra: Path,
    revision_a: Path,
    revision_b: Path,
    salida: Path,
    adjudicaciones: Path | None = None,
) -> dict[str, int]:
    sample = _leer(muestra, MUESTRA)
    reviews_a = _leer(revision_a, REVISIONES)
    reviews_b = _leer(revision_b, REVISIONES)
    decisions = (
        _leer(adjudicaciones, ADJUDICACIONES) if adjudicaciones else plantilla_adjudicacion(sample)
    )
    comparison = comparar_revisiones(sample, reviews_a, reviews_b, decisions)
    if salida.exists():
        raise ValueError("La carpeta de salida ya existe")
    salida.mkdir(parents=True)
    _escribir(salida / "comparacion.csv", COTEJO, comparison["comparacion"])
    _escribir(salida / "resumen.csv", RESUMEN, comparison["resumen"])
    _escribir(salida / "adjudicaciones.csv", ADJUDICACIONES, decisions)
    discrepant = [
        r
        for r in comparison["comparacion"]
        if r["estado_acuerdo"] in {"discrepa_presencia", "difiere_configuracion_literal"}
    ]
    _escribir(salida / "desacuerdos.csv", COTEJO, discrepant)
    manifest = {
        "contrato": CONTRATO,
        "origen": "C10-1",
        "revision_asistida": True,
        "anotacion_ciega": False,
        "golden_v2": False,
        "evaluacion_de_modelo": False,
        "entradas": {
            "muestra": muestra.name,
            "revision_a": revision_a.name,
            "revision_b": revision_b.name,
            "adjudicaciones": adjudicaciones.name if adjudicaciones else None,
        },
        "n_unidades": len(sample),
        "n_desacuerdos": len(discrepant),
        "n_doble_revision_evaluable": sum(
            r["dos_revisiones_evaluables"] for r in comparison["resumen"]
        ),
        "n_adjudicaciones_resueltas": sum(
            r["adjudicaciones_resueltas"] for r in comparison["resumen"]
        ),
    }
    (salida / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return {
        "unidades": len(sample),
        "desacuerdos": len(discrepant),
        "adjudicaciones": manifest["n_adjudicaciones_resueltas"],
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="C11: comparar dos revisiones asistidas C10")
    parser.add_argument("--muestra", type=Path, required=True)
    parser.add_argument("--revision-a", type=Path, required=True)
    parser.add_argument("--revision-b", type=Path, required=True)
    parser.add_argument("--adjudicaciones", type=Path)
    parser.add_argument("--salida", type=Path, required=True)
    args = parser.parse_args(argv)
    print(
        json.dumps(
            exportar_acuerdo(
                args.muestra, args.revision_a, args.revision_b, args.salida, args.adjudicaciones
            ),
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
