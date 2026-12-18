"""C11: revisiones independientes, adjudicación explícita y límites metodológicos."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from emoparse.analysis.acuerdo_revision_c11 import (
    comparar_revisiones,
    exportar_acuerdo,
    plantilla_adjudicacion,
)
from emoparse.analysis.revision_transversal import plantilla_revision, preparar_muestra
from tests.andamio.test_voces_periodismo_c9 import _fixture


def _sample(tmp_path: Path) -> tuple[Path, list[dict], list[dict], list[dict]]:
    db = tmp_path / "notas.sqlite"
    _fixture(db)
    original = preparar_muestra([("c9", db, "articulo_periodistico")], cuota=10)
    a, b = plantilla_revision(original), plantilla_revision(original)
    for index, (left, right) in enumerate(zip(a, b, strict=True)):
        for name, item in (("a", left), ("b", right)):
            item["anotador"] = name
            item["fecha_revision"] = "2026-11-10"
        if index == 0:
            left["hay_emocion_humana"] = right["hay_emocion_humana"] = "no"
        elif index == 1:
            left["hay_emocion_humana"] = right["hay_emocion_humana"] = "si"
            data = json.dumps([{"tipo": "temor", "experienciador": "alguien", "fuente": "crisis"}])
            left["emociones_humanas_json"] = right["emociones_humanas_json"] = data
        else:
            left["hay_emocion_humana"] = "si"
            left["emociones_humanas_json"] = json.dumps(
                [
                    {"tipo": "alegría", "experienciador": "alguien", "fuente": "proyecto"},
                ]
            )
            right["hay_emocion_humana"] = "no"
    return db, original, a, b


def test_contraste_y_denominadores(tmp_path: Path) -> None:
    db, sample, a, b = _sample(tmp_path)
    before = db.read_bytes()
    out = comparar_revisiones(sample, a, b)
    assert len(out["comparacion"]) == 3
    assert {r["estado_acuerdo"] for r in out["comparacion"]} == {
        "coincide_sin_emocion",
        "coincide_configuracion_literal",
        "discrepa_presencia",
    }
    summary = out["resumen"]
    assert sum(r["dos_revisiones_evaluables"] for r in summary) == 3
    assert sum(r["desacuerdos_presencia"] for r in summary) == 1
    assert sum(r["acuerdos_presencia"] for r in summary) == 2
    assert all(r["estado_adjudicacion"] == "pendiente" for r in out["comparacion"])
    assert db.read_bytes() == before


def test_configuracion_literal_distinta_sin_equivalencia(tmp_path: Path) -> None:
    _, sample, a, b = _sample(tmp_path)
    b[1]["emociones_humanas_json"] = json.dumps(
        [
            {"tipo": "miedo", "experienciador": "alguien", "fuente": "crisis"},
        ]
    )
    out = comparar_revisiones(sample, a, b)
    assert any(r["estado_acuerdo"] == "difiere_configuracion_literal" for r in out["comparacion"])
    assert sum(r["desacuerdos_presencia"] for r in out["resumen"]) == 1
    assert sum(r["diferencias_configuracion_literal"] for r in out["resumen"]) == 1


def test_sin_par_comparable_y_annotadores_distintos(tmp_path: Path) -> None:
    _, sample, a, b = _sample(tmp_path)
    b[0]["hay_emocion_humana"] = "pendiente"
    b[0]["anotador"] = ""
    b[0]["fecha_revision"] = ""
    out = comparar_revisiones(sample, a, b)
    assert sum(r["sin_par_comparable"] for r in out["resumen"]) == 1
    assert sum(r["dos_revisiones_evaluables"] for r in out["resumen"]) == 2
    b[0] = dict(a[0])
    with pytest.raises(ValueError, match="anotadores distintos"):
        comparar_revisiones(sample, a, b)


def test_adjudicacion_manual_y_protecciones(tmp_path: Path) -> None:
    _, sample, a, b = _sample(tmp_path)
    final = plantilla_adjudicacion(sample)
    last = final[-1]
    last.update(
        decision_final="si",
        adjudicador="c",
        fecha_adjudicacion="2026-11-10",
        emociones_finales_json=json.dumps(
            [
                {"tipo": "alegría", "experienciador": "alguien", "fuente": "proyecto"},
            ]
        ),
    )
    result = comparar_revisiones(sample, a, b, final)
    assert sum(r["adjudicaciones_resueltas"] for r in result["resumen"]) == 1
    final[-1]["huella_unidad"] = "incorrecta"
    with pytest.raises(ValueError, match="huella"):
        comparar_revisiones(sample, a, b, final)
    final[-1]["huella_unidad"] = sample[-1]["huella_unidad"]
    final[-1]["fecha_adjudicacion"] = "2026-23-99"
    with pytest.raises(ValueError, match="Fecha"):
        comparar_revisiones(sample, a, b, final)
    final[-1]["fecha_adjudicacion"] = "2026-11-10"
    final[-1]["emociones_finales_json"] = "[]"
    with pytest.raises(ValueError, match="emoción adjudicada"):
        comparar_revisiones(sample, a, b, final)


def test_sin_duplicar_y_fingerprint_estricto(tmp_path: Path) -> None:
    _, sample, a, b = _sample(tmp_path)
    with pytest.raises(ValueError, match="muestra"):
        comparar_revisiones(sample + sample[:1], a, b)
    sample[0]["texto"] += " cambiado"
    with pytest.raises(ValueError, match="huella"):
        comparar_revisiones(sample, a, b)


def test_exportacion_cli_con_csv_externos(tmp_path: Path) -> None:
    db, sample, a, b = _sample(tmp_path)
    before = db.read_bytes()
    source = tmp_path / "muestra.csv"
    f_a, f_b = tmp_path / "a.csv", tmp_path / "b.csv"
    for path, rows in ((source, sample), (f_a, a), (f_b, b)):
        with path.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
    destination = tmp_path / "c11"
    result = exportar_acuerdo(source, f_a, f_b, destination)
    assert result == {"unidades": 3, "desacuerdos": 1, "adjudicaciones": 0}
    assert {p.name for p in destination.iterdir()} == {
        "comparacion.csv",
        "desacuerdos.csv",
        "resumen.csv",
        "adjudicaciones.csv",
        "manifest.json",
    }
    manifest = json.loads((destination / "manifest.json").read_text())
    assert manifest["anotacion_ciega"] is False
    assert manifest["golden_v2"] is False
    assert db.read_bytes() == before
    with pytest.raises(ValueError, match="ya existe"):
        exportar_acuerdo(source, f_a, f_b, destination)


def test_interfaz_y_golden_separados() -> None:
    root = Path(__file__).resolve().parents[2]
    ui = (root / "src/emoparse/app/components/tab_revision_transversal.py").read_text()
    assert "render_acuerdo_revision(muestra)" not in ui  # variable usada: sample
    assert "render_acuerdo_revision(sample)" in ui
    assert (root / "src/emoparse/app/components/tab_acuerdo_revision_c11.py").is_file()
    assert (root / "src/emoparse/evaluation/golden.py").is_file()
