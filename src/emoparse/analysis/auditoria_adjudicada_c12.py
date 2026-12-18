"""C12: auditoría descriptiva de predicciones C10 frente a adjudicaciones C11.

La muestra fue seleccionada con estratificación y las personas conocieron las
predicciones. Estos indicadores no sustituyen la evaluación ciega con golden.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from emoparse.analysis.acuerdo_revision_c11 import (
    ADJUDICACIONES,
    _escribir,
    _leer,
    comparar_revisiones,
)
from emoparse.analysis.revision_transversal import MUESTRA, REVISIONES

CONTRATO = "C12-1"
DETALLE = (
    "clave",
    "huella_unidad",
    "corrida",
    "genero",
    "estrato",
    "codigo",
    "unidad_idx",
    "texto",
    "n_emociones_modelo",
    "decision_final",
    "estado_auditoria",
    "resultado_presencia",
    "comparacion_configuracion_literal",
    "emociones_modelo_json",
    "emociones_finales_json",
    "estado_acuerdo_c11",
    "adjudicador",
    "fecha_adjudicacion",
)
RESUMEN = (
    "corrida",
    "genero",
    "estrato",
    "unidades_muestra",
    "doble_revision_evaluable",
    "adjudicadas_si_no",
    "adjudicadas_no_evaluables",
    "pendientes_adjudicacion",
    "sin_par_evaluable",
    "tp",
    "fp",
    "fn",
    "tn",
    "precision_descriptiva",
    "exhaustividad_descriptiva",
    "f1_descriptivo",
    "acuerdo_presencia",
    "positivas_en_ambos",
    "coincidencia_configuracion_literal",
    "diferencia_configuracion_literal",
    "denominador",
    "interpretacion",
)


def _valor(obj: Mapping[str, Any], clave: str) -> str:
    return "" if obj.get(clave) is None else str(obj[clave])


def _modelo_emociones(row: Mapping[str, Any]) -> list[tuple[str, str, str]]:
    try:
        n = int(_valor(row, "n_emociones_modelo"))
        raw = json.loads(_valor(row, "emociones_modelo_json"))
    except (ValueError, TypeError) as exc:
        raise ValueError("Número o JSON de emociones modelo inválido") from exc
    if n < 0 or not isinstance(raw, list) or len(raw) != n:
        raise ValueError("El recuento de emociones del modelo difiere de su JSON")
    result = []
    for element in raw:
        if not isinstance(element, dict):
            raise ValueError("Una emoción del modelo no es un objeto JSON")
        fields = (element.get("tipo"), element.get("experienciador"), element.get("fuente"))
        if not all(isinstance(x, str) for x in fields):
            raise ValueError("Faltan campos literales en una emoción del modelo")
        result.append(tuple(x.strip() for x in fields))
    return sorted(result)


def _humanas(row: Mapping[str, Any]) -> list[tuple[str, str, str]]:
    raw = json.loads(_valor(row, "emociones_finales_json"))
    return sorted(
        (e["tipo"].strip(), e["experienciador"].strip(), e["fuente"].strip()) for e in raw
    )


def _ratio(n: int, d: int) -> str:
    return f"{n / d:.6f}" if d else ""


def auditar_adjudicaciones(
    muestra: Sequence[Mapping[str, Any]],
    revision_a: Sequence[Mapping[str, Any]],
    revision_b: Sequence[Mapping[str, Any]],
    adjudicaciones: Sequence[Mapping[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    """Audita casos adjudicados, conservando faltantes fuera de los denominadores.

    C11 realiza la verificación de huellas, anotadores, estados y adjudicación.
    """
    cotejo = comparar_revisiones(muestra, revision_a, revision_b, adjudicaciones)
    keyed = {_valor(row, "clave"): row for row in muestra}
    finales = {_valor(row, "clave"): row for row in adjudicaciones}
    details: list[dict[str, Any]] = []
    summaries: dict[tuple[str, str, str], Counter[str]] = defaultdict(Counter)
    total: Counter[str] = Counter()
    for row in cotejo["comparacion"]:
        key = _valor(row, "clave")
        unit = keyed[key]
        final = finales[key]
        model = _modelo_emociones(unit)
        decision = _valor(row, "decision_final")
        comparable = _valor(row, "comparacion_presencia") != "sin_comparacion"
        result = ""
        literal = ""
        if not comparable:
            state = "sin_par_evaluable"
        elif decision == "pendiente":
            state = "pendiente"
        elif decision == "no_evaluable":
            state = "no_evaluable"
        else:
            state = "evaluada"
            observed = bool(model)
            reviewed = decision == "si"
            result = (
                "tp" if observed and reviewed else "fp" if observed else "fn" if reviewed else "tn"
            )
            if observed and reviewed:
                literal = "coincide" if model == _humanas(final) else "difiere"
        details.append(
            {
                "clave": key,
                "huella_unidad": _valor(row, "huella_unidad"),
                "corrida": _valor(row, "corrida"),
                "genero": _valor(row, "genero"),
                "estrato": _valor(row, "estrato"),
                "codigo": _valor(row, "codigo"),
                "unidad_idx": _valor(row, "unidad_idx"),
                "texto": _valor(unit, "texto"),
                "n_emociones_modelo": len(model),
                "decision_final": decision,
                "estado_auditoria": state,
                "resultado_presencia": result,
                "comparacion_configuracion_literal": literal,
                "emociones_modelo_json": _valor(unit, "emociones_modelo_json"),
                "emociones_finales_json": _valor(final, "emociones_finales_json"),
                "estado_acuerdo_c11": _valor(row, "estado_acuerdo"),
                "adjudicador": _valor(row, "adjudicador"),
                "fecha_adjudicacion": _valor(row, "fecha_adjudicacion"),
            }
        )
        group = (_valor(row, "corrida"), _valor(row, "genero"), _valor(row, "estrato"))
        for counts in (summaries[group], total):
            counts["unidades_muestra"] += 1
            if comparable:
                counts["doble_revision_evaluable"] += 1
            counts[
                {
                    "evaluada": "adjudicadas_si_no",
                    "no_evaluable": "adjudicadas_no_evaluables",
                    "pendiente": "pendientes_adjudicacion",
                    "sin_par_evaluable": "sin_par_evaluable",
                }[state]
            ] += 1
            if result:
                counts[result] += 1
            if literal:
                counts["positivas_en_ambos"] += 1
                counts[
                    "coincidencia_configuracion_literal"
                    if literal == "coincide"
                    else "diferencia_configuracion_literal"
                ] += 1

    def summarize(group: tuple[str, str, str], counts: Counter[str]) -> dict[str, Any]:
        tp, fp, fn, tn = (counts[k] for k in ("tp", "fp", "fn", "tn"))
        inspected = tp + fp + fn + tn
        return {
            "corrida": group[0],
            "genero": group[1],
            "estrato": group[2],
            "unidades_muestra": counts["unidades_muestra"],
            "doble_revision_evaluable": counts["doble_revision_evaluable"],
            "adjudicadas_si_no": inspected,
            "adjudicadas_no_evaluables": counts["adjudicadas_no_evaluables"],
            "pendientes_adjudicacion": counts["pendientes_adjudicacion"],
            "sin_par_evaluable": counts["sin_par_evaluable"],
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "tn": tn,
            "precision_descriptiva": _ratio(tp, tp + fp),
            "exhaustividad_descriptiva": _ratio(tp, tp + fn),
            "f1_descriptivo": _ratio(2 * tp, 2 * tp + fp + fn),
            "acuerdo_presencia": _ratio(tp + tn, inspected),
            "positivas_en_ambos": counts["positivas_en_ambos"],
            "coincidencia_configuracion_literal": counts["coincidencia_configuracion_literal"],
            "diferencia_configuracion_literal": counts["diferencia_configuracion_literal"],
            "denominador": "unidades_adjudicadas_si_no_con_doble_revision_evaluable",
            "interpretacion": "descriptiva_muestra_estratificada_asistida_sin_golden",
        }

    summary = [summarize(group, counts) for group, counts in sorted(summaries.items())]
    summary.append(summarize(("TOTAL", "todos", "todos"), total))
    errors = [
        row
        for row in details
        if row["resultado_presencia"] in {"fp", "fn"}
        or row["comparacion_configuracion_literal"] == "difiere"
    ]
    return {"detalle": details, "resumen": summary, "casos_revision": errors}


def exportar_auditoria(
    muestra: Path,
    revision_a: Path,
    revision_b: Path,
    adjudicaciones: Path,
    salida: Path,
) -> dict[str, int]:
    sample = _leer(muestra, MUESTRA)
    a = _leer(revision_a, REVISIONES)
    b = _leer(revision_b, REVISIONES)
    final = _leer(adjudicaciones, ADJUDICACIONES)
    result = auditar_adjudicaciones(sample, a, b, final)
    if salida.exists():
        raise ValueError("La carpeta de salida ya existe")
    salida.mkdir(parents=True)
    for file, cols in (
        ("detalle.csv", DETALLE),
        ("resumen.csv", RESUMEN),
        ("casos_revision.csv", DETALLE),
    ):
        _escribir(salida / file, cols, result[file.removesuffix(".csv")])
    manifest = {
        "contrato": CONTRATO,
        "origen": "C10-1 + C11-1",
        "revision_asistida": True,
        "anotacion_ciega": False,
        "golden_v2": False,
        "interpretacion": "indicadores_descriptivos_de_muestra_adjudicada_no_probabilistica",
        "entradas": {
            "muestra": muestra.name,
            "revision_a": revision_a.name,
            "revision_b": revision_b.name,
            "adjudicaciones": adjudicaciones.name,
        },
        "n_unidades": len(result["detalle"]),
        "n_adjudicadas_evaluables": result["resumen"][-1]["adjudicadas_si_no"],
        "n_casos_revision": len(result["casos_revision"]),
    }
    (salida / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return {
        "unidades": len(result["detalle"]),
        "evaluadas": manifest["n_adjudicadas_evaluables"],
        "casos_revision": len(result["casos_revision"]),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="C12: auditoría posadjudicación de muestra asistida C10/C11"
    )
    parser.add_argument("--muestra", type=Path, required=True)
    parser.add_argument("--revision-a", type=Path, required=True)
    parser.add_argument("--revision-b", type=Path, required=True)
    parser.add_argument("--adjudicaciones", type=Path, required=True)
    parser.add_argument("--salida", type=Path, required=True)
    args = parser.parse_args(argv)
    result = exportar_auditoria(
        args.muestra, args.revision_a, args.revision_b, args.adjudicaciones, args.salida
    )
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
