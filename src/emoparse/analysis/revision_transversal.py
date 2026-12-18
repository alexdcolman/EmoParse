"""Muestreo y revisión humana exploratoria de las salidas de EmoParse.

Una revisión informada por las predicciones no constituye anotación ciega ni
reemplaza el golden v2. Las SQLite de origen se consultan en modo lectura.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from emoparse.analysis.investigacion import leer_matrices

CONTRATO = "C10-1"
GENEROS = {"tuit", "discurso_presidencial", "articulo_periodistico"}
DECISIONES = {"pendiente", "si", "no", "no_evaluable"}
MUESTRA = (
    "clave",
    "huella_unidad",
    "corrida",
    "genero",
    "codigo",
    "unidad_idx",
    "fecha",
    "autor_cuenta",
    "estrato",
    "texto",
    "n_emociones_modelo",
    "emociones_modelo_json",
    "juez_cuestionado",
    "juez_error",
)
REVISIONES = (
    "clave",
    "huella_unidad",
    "hay_emocion_humana",
    "emociones_humanas_json",
    "anotador",
    "fecha_revision",
    "comentario_revision",
)
CONTRASTES = (
    *MUESTRA,
    "hay_emocion_humana",
    "emociones_humanas_json",
    "anotador",
    "fecha_revision",
    "comentario_revision",
    "comparacion_presencia",
)
RESUMEN = (
    "corrida",
    "genero",
    "estrato",
    "unidades_muestra",
    "unidades_revisadas",
    "sin_resolver",
    "no_evaluables",
    "coinciden_en_presencia",
    "solo_modelo",
    "solo_revision_humana",
    "ninguno_detecta",
    "base_comparacion",
)


def _sha(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _text(value: Any) -> str:
    return "" if value is None else str(value)


def _stratum(relations: Sequence[Mapping[str, Any]]) -> str:
    if not relations:
        return "sin_deteccion"
    if any(_text(r.get("juez_estado")) in ("cuestionado", "error") for r in relations):
        return "con_alerta_juez"
    if any(_text(r.get("normalizacion_estado")) != "normalizada" for r in relations):
        return "sin_normalizacion_completa"
    return "con_deteccion"


def preparar_muestra(
    fuentes: Sequence[tuple[str, Path, str | None]],
    *,
    cuota: int = 30,
    semilla: int = 17,
) -> list[dict[str, Any]]:
    """Muestra determinista por género y estratos, con textos de unidades neutras."""
    if cuota < 1 or cuota > 100000:
        raise ValueError("La cuota debe estar entre 1 y 100000")
    if not fuentes:
        raise ValueError("Se requiere al menos una SQLite")
    labels = [label for label, _, _ in fuentes]
    if any(not label.strip() for label in labels) or len(set(labels)) != len(labels):
        raise ValueError("Las etiquetas de corridas deben ser distintas y no vacías")
    all_rows: list[dict[str, Any]] = []
    for label, db, genre in fuentes:
        if genre is not None and genre not in GENEROS:
            raise ValueError(f"Género no compatible: {genre}")
        matrices = leer_matrices(db, genero=genre)
        by_unit: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
        for rel in matrices["relaciones_emocionales"]:
            by_unit[(str(rel["codigo"]), int(rel["unidad_idx"]))].append(rel)
        for unit in matrices["unidades"]:
            code, index = str(unit["codigo"]), int(unit["unidad_idx"])
            relations = sorted(by_unit[(code, index)], key=lambda r: int(r["emocion_idx"]))
            text = _text(unit["texto"])
            gen = _text(unit["genero"])
            if gen not in GENEROS:
                raise ValueError(f"Género inesperado en {label}: {gen}")
            identity = json.dumps(
                [label, gen, code, index, text], ensure_ascii=False, separators=(",", ":")
            )
            emotional = [
                {
                    "emocion_idx": int(rel["emocion_idx"]),
                    "tipo": _text(rel["emocion_original"]),
                    "tipo_canonico": _text(rel["emocion_canonica"]),
                    "experienciador": _text(rel["experienciador"]),
                    "fuente": _text(rel["fuente"]),
                    "foria": _text(rel["foria"]),
                    "estatuto_realizacion": _text(rel["estatuto_realizacion"]),
                    "modo_existencia_historico": _text(rel["modo_existencia_historico"]),
                    "juez_estado": _text(rel["juez_estado"]),
                }
                for rel in relations
            ]
            all_rows.append(
                {
                    "clave": _sha(identity),
                    "huella_unidad": _sha(text),
                    "corrida": label,
                    "genero": gen,
                    "codigo": code,
                    "unidad_idx": index,
                    "fecha": _text(unit["fecha"]),
                    "autor_cuenta": _text(unit["autor_cuenta"]),
                    "estrato": _stratum(relations),
                    "texto": text,
                    "n_emociones_modelo": len(relations),
                    "emociones_modelo_json": json.dumps(
                        emotional, ensure_ascii=False, sort_keys=True
                    ),
                    "juez_cuestionado": sum(r["juez_estado"] == "cuestionado" for r in relations),
                    "juez_error": sum(r["juez_estado"] == "error" for r in relations),
                }
            )
    keys = [row["clave"] for row in all_rows]
    if len(set(keys)) != len(keys):
        raise ValueError("Dos unidades distintas tienen la misma clave de revisión")
    grouped: dict[str, dict[str, list[dict[str, Any]]]] = defaultdict(lambda: defaultdict(list))
    for row in all_rows:
        grouped[row["genero"]][row["estrato"]].append(row)
    selection = []
    for gen in sorted(grouped):
        strata = grouped[gen]
        for rows in strata.values():
            rows.sort(key=lambda r: _sha(f"{semilla}|{r['clave']}"))
        kinds = sorted(strata)
        selected = 0
        while selected < cuota and kinds:
            remaining = []
            for kind in kinds:
                if strata[kind] and selected < cuota:
                    selection.append(strata[kind].pop(0))
                    selected += 1
                if strata[kind]:
                    remaining.append(kind)
            kinds = remaining
    return sorted(
        selection, key=lambda r: (r["genero"], r["corrida"], r["codigo"], r["unidad_idx"])
    )


def plantilla_revision(muestra: Sequence[Mapping[str, Any]]) -> list[dict[str, str]]:
    return [
        {
            "clave": _text(r["clave"]),
            "huella_unidad": _text(r["huella_unidad"]),
            "hay_emocion_humana": "pendiente",
            "emociones_humanas_json": "",
            "anotador": "",
            "fecha_revision": "",
            "comentario_revision": "",
        }
        for r in muestra
    ]


def cotejar_revision(
    muestra: Sequence[Mapping[str, Any]],
    revisiones: Sequence[Mapping[str, Any]],
) -> dict[str, list[dict[str, Any]]]:
    """Cruza decisiones declaradas; solo compara presencia, sin equivalencia semántica."""
    indexed = {_text(row["clave"]): row for row in muestra}
    if len(indexed) != len(muestra) or len(revisiones) != len(indexed):
        raise ValueError("La revisión debe cubrir cada clave de la muestra una sola vez")
    keys = [_text(row["clave"]) for row in revisiones]
    if len(set(keys)) != len(keys):
        raise ValueError("Clave repetida en revisión")
    seen: set[str] = set()
    outputs = []
    for review in revisiones:
        if set(REVISIONES) - set(review):
            raise ValueError("Faltan columnas obligatorias en la revisión")
        key = _text(review["clave"])
        if key in seen or key not in indexed:
            raise ValueError("Clave desconocida o repetida en revisión")
        seen.add(key)
        unit = indexed[key]
        if _text(review["huella_unidad"]) != _text(unit["huella_unidad"]):
            raise ValueError("La huella del texto no coincide")
        decision = _text(review["hay_emocion_humana"]).strip() or "pendiente"
        if decision not in DECISIONES:
            raise ValueError("Decisión de revisión inválida")
        annotation = _text(review["emociones_humanas_json"]).strip()
        annotator = _text(review["anotador"]).strip()
        date = _text(review["fecha_revision"]).strip()
        if decision in {"si", "no"}:
            if not annotator or not date:
                raise ValueError("La revisión resuelta requiere anotador y fecha")
            try:
                from datetime import date as date_cls

                date_cls.fromisoformat(date)
            except ValueError as exc:
                raise ValueError("Fecha de revisión inválida (AAAA-MM-DD)") from exc
        if decision == "si":
            try:
                data = json.loads(annotation)
            except ValueError as exc:
                raise ValueError("Las emociones humanas deben ser JSON válido") from exc
            if (
                not isinstance(data, list)
                or not data
                or not all(
                    isinstance(e, dict)
                    and all(
                        isinstance(e.get(field), str) and e[field].strip()
                        for field in ("tipo", "experienciador", "fuente")
                    )
                    for e in data
                )
            ):
                raise ValueError(
                    "Se requiere una lista de emociones con tipo, experienciador y fuente"
                )
        elif annotation:
            raise ValueError("Solo las decisiones 'si' admiten emociones humanas")
        detected = int(unit["n_emociones_modelo"]) > 0
        outcome = "pendiente"
        if decision == "no_evaluable":
            outcome = "no_evaluable"
        elif decision == "si":
            outcome = "coinciden_en_presencia" if detected else "solo_revision_humana"
        elif decision == "no":
            outcome = "solo_modelo" if detected else "ninguno_detecta"
        outputs.append(
            {
                **unit,
                **{f: _text(review[f]) for f in REVISIONES[2:]},
                "comparacion_presencia": outcome,
            }
        )
    outputs.sort(key=lambda r: (r["genero"], r["corrida"], r["codigo"], int(r["unidad_idx"])))
    count: dict[tuple[str, str, str], Counter[str]] = defaultdict(Counter)
    for row in outputs:
        count[(row["corrida"], row["genero"], row["estrato"])][row["comparacion_presencia"]] += 1
    summary = []
    for (corrida, genre, stratum), c in sorted(count.items()):
        n = sum(c.values())
        compared = sum(
            c[x]
            for x in (
                "coinciden_en_presencia",
                "solo_modelo",
                "solo_revision_humana",
                "ninguno_detecta",
            )
        )
        summary.append(
            {
                "corrida": corrida,
                "genero": genre,
                "estrato": stratum,
                "unidades_muestra": n,
                "unidades_revisadas": compared,
                "sin_resolver": c["pendiente"],
                "no_evaluables": c["no_evaluable"],
                "coinciden_en_presencia": c["coinciden_en_presencia"],
                "solo_modelo": c["solo_modelo"],
                "solo_revision_humana": c["solo_revision_humana"],
                "ninguno_detecta": c["ninguno_detecta"],
                "base_comparacion": "unidades revisadas y evaluables; muestra estratificada, no aleatoria simple",
            }
        )
    return {"contrastes": outputs, "resumen": summary}


def leer_revisiones(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        if reader.fieldnames is None or set(REVISIONES) - set(reader.fieldnames):
            raise ValueError("CSV sin columnas de revisión C10")
        return list(reader)


def _csv(path: Path, columns: tuple[str, ...], rows: Sequence[Mapping[str, Any]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def exportar_revision(
    fuentes: Sequence[tuple[str, Path, str | None]],
    destino: Path,
    *,
    cuota: int = 30,
    semilla: int = 17,
    revision: Path | None = None,
) -> dict[str, int]:
    muestra = preparar_muestra(fuentes, cuota=cuota, semilla=semilla)
    updates = leer_revisiones(revision) if revision else plantilla_revision(muestra)
    tables = cotejar_revision(muestra, updates)
    if destino.exists():
        raise ValueError("La carpeta de exportación ya existe")
    destino.mkdir(parents=True)
    _csv(destino / "muestra.csv", MUESTRA, muestra)
    _csv(destino / "revisiones.csv", REVISIONES, updates)
    _csv(destino / "contrastes.csv", CONTRASTES, tables["contrastes"])
    _csv(destino / "resumen.csv", RESUMEN, tables["resumen"])
    manifest = {
        "contrato": CONTRATO,
        "tipo": "revision_exploratoria_asistida",
        "anotacion_ciega": False,
        "sustituye_golden_v2": False,
        "fuentes": [
            {"corrida": label, "genero_solicitado": gen, "sqlite": db.name}
            for label, db, gen in fuentes
        ],
        "semilla": semilla,
        "cuota_maxima_por_genero": cuota,
        "unidades_seleccionadas": len(muestra),
        "unidades_revisadas": sum(
            r["comparacion_presencia"] not in {"pendiente", "no_evaluable"}
            for r in tables["contrastes"]
        ),
    }
    (destino / "manifest.json").write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    return {"unidades": len(muestra), "revisadas": manifest["unidades_revisadas"]}


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Revisión humana exploratoria sobre corridas EmoParse"
    )
    parser.add_argument(
        "--fuente", action="append", required=True, metavar="ETIQUETA:GENERO:SQLITE"
    )
    parser.add_argument("--salida", type=Path, required=True)
    parser.add_argument("--cuota", type=int, default=30)
    parser.add_argument("--semilla", type=int, default=17)
    parser.add_argument("--revision", type=Path)
    args = parser.parse_args(argv)
    sources = []
    for item in args.fuente:
        parts = item.split(":", 2)
        if len(parts) != 3 or parts[1] not in GENEROS:
            parser.error("Usar ETIQUETA:GENERO:SQLITE, con género explícito")
        sources.append((parts[0], Path(parts[2]), parts[1]))
    result = exportar_revision(
        sources, args.salida, cuota=args.cuota, semilla=args.semilla, revision=args.revision
    )
    print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
