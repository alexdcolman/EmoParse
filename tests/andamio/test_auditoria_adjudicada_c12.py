"""C12: denominadores auditables y separación de la referencia golden."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from emoparse.analysis.acuerdo_revision_c11 import plantilla_adjudicacion
from emoparse.analysis.auditoria_adjudicada_c12 import (
    auditar_adjudicaciones,
    exportar_auditoria,
)
from tests.andamio.test_acuerdo_revision_c11 import _sample


def _casos(tmp_path: Path):
    db, sample, a, b = _sample(tmp_path)
    adjud = plantilla_adjudicacion(sample)
    for pos, row in enumerate(adjud):
        row.update(
            decision_final="no" if pos == 0 else "si",
            adjudicador="c",
            fecha_adjudicacion="2026-11-10",
        )
        if pos:
            row["emociones_finales_json"] = json.dumps(
                [
                    {"tipo": "miedo", "experienciador": "diputada", "fuente": "votación"},
                ]
            )
    return db, sample, a, b, adjud


def test_matriz_y_denominador_posadjudicacion(tmp_path: Path) -> None:
    db, sample, a, b, finals = _casos(tmp_path)
    initial = db.read_bytes()
    outcome = auditar_adjudicaciones(sample, a, b, finals)
    total = outcome["resumen"][-1]
    assert total["unidades_muestra"] == 3
    assert total["adjudicadas_si_no"] == 3
    assert sum(total[name] for name in ("tp", "fp", "fn", "tn")) == 3
    assert (total["tp"], total["fp"], total["fn"], total["tn"]) == (1, 1, 1, 0)
    assert total["precision_descriptiva"] == "0.500000"
    assert total["exhaustividad_descriptiva"] == "0.500000"
    assert total["f1_descriptivo"] == "0.500000"
    assert total["acuerdo_presencia"] == "0.333333"
    assert len(outcome["casos_revision"]) == 3
    assert db.read_bytes() == initial


def test_pendientes_y_no_evaluables_fuera_de_denominador(tmp_path: Path) -> None:
    _, sample, a, b, finals = _casos(tmp_path)
    finals[0].update(decision_final="pendiente", adjudicador="", fecha_adjudicacion="")
    finals[2].update(decision_final="no_evaluable", emociones_finales_json="")
    output = auditar_adjudicaciones(sample, a, b, finals)
    total = output["resumen"][-1]
    assert total["adjudicadas_si_no"] == 1
    assert total["pendientes_adjudicacion"] == 1
    assert total["adjudicadas_no_evaluables"] == 1
    assert total["precision_descriptiva"] == ""
    assert total["exhaustividad_descriptiva"] == "0.000000"


def test_casos_sin_doble_revision_separados(tmp_path: Path) -> None:
    _, sample, a, b, finals = _casos(tmp_path)
    b[0].update(hay_emocion_humana="pendiente", anotador="", fecha_revision="")
    finals[0].update(decision_final="pendiente", adjudicador="", fecha_adjudicacion="")
    output = auditar_adjudicaciones(sample, a, b, finals)
    assert output["resumen"][-1]["sin_par_evaluable"] == 1
    assert output["resumen"][-1]["adjudicadas_si_no"] == 2
    finals[0].update(decision_final="no", adjudicador="c", fecha_adjudicacion="2026-11-10")
    with pytest.raises(ValueError, match="sin dos revisiones evaluables"):
        auditar_adjudicaciones(sample, a, b, finals)


def test_una_misma_unidad_no_acepta_huella_alterada(tmp_path: Path) -> None:
    _, sample, a, b, finals = _casos(tmp_path)
    finals[0]["huella_unidad"] = "no-coincide"
    with pytest.raises(ValueError, match="huella"):
        auditar_adjudicaciones(sample, a, b, finals)


def test_recuento_modelo_inconsistente_falla(tmp_path: Path) -> None:
    _, sample, a, b, finals = _casos(tmp_path)
    sample[0]["n_emociones_modelo"] = "77"
    with pytest.raises(ValueError, match="recuento"):
        auditar_adjudicaciones(sample, a, b, finals)


def test_configuracion_literal_sin_equivalencia_semantica(tmp_path: Path) -> None:
    _, sample, a, b, finals = _casos(tmp_path)
    # El tercer texto se conserva como TP, pero la etiqueta y el experienciador no coinciden.
    output = auditar_adjudicaciones(sample, a, b, finals)
    assert output["resumen"][-1]["positivas_en_ambos"] == 1
    assert output["resumen"][-1]["diferencia_configuracion_literal"] == 1
    assert output["resumen"][-1]["coincidencia_configuracion_literal"] == 0


def test_cli_exporta_fuera_de_sqlite_y_no_sobrescribe(tmp_path: Path) -> None:
    db, sample, a, b, finals = _casos(tmp_path)
    before = db.read_bytes()
    inputs = []
    for filename, rows in (
        ("muestra.csv", sample),
        ("a.csv", a),
        ("b.csv", b),
        ("final.csv", finals),
    ):
        path = tmp_path / filename
        with path.open("w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
        inputs.append(path)
    output = tmp_path / "c12"
    assert exportar_auditoria(*inputs, output) == {
        "unidades": 3,
        "evaluadas": 3,
        "casos_revision": 3,
    }
    assert {f.name for f in output.iterdir()} == {
        "detalle.csv",
        "resumen.csv",
        "casos_revision.csv",
        "manifest.json",
    }
    manifest = json.loads((output / "manifest.json").read_text())
    assert manifest["anotacion_ciega"] is False
    assert manifest["golden_v2"] is False
    assert db.read_bytes() == before
    with pytest.raises(ValueError, match="ya existe"):
        exportar_auditoria(*inputs, output)


def test_interfaz_separada_y_golden_intacto() -> None:
    root = Path(__file__).resolve().parents[2]
    ui = (root / "src/emoparse/app/components/tab_acuerdo_revision_c11.py").read_text()
    assert "render_c12(muestra, review_a, review_b, adjudications)" in ui
    assert (root / "src/emoparse/evaluation/golden.py").is_file()
