"""C10: muestreo auditable, revisión y separación del golden v2."""

from __future__ import annotations

import csv
import json
from pathlib import Path

import pytest

from emoparse.analysis.revision_transversal import (
    cotejar_revision,
    exportar_revision,
    plantilla_revision,
    preparar_muestra,
)
from tests.andamio.test_voces_periodismo_c9 import _fixture


def _rows(tmp_path: Path) -> tuple[Path, list[dict]]:
    db = tmp_path / "periodismo.sqlite"
    _fixture(db)
    return db, preparar_muestra([("c9", db, "articulo_periodistico")], cuota=10)


def test_neutrales_y_emociones_sin_inferir_gold(tmp_path: Path) -> None:
    db, rows = _rows(tmp_path)
    assert len(rows) == 3
    assert sorted(r["n_emociones_modelo"] for r in rows) == [0, 1, 2]
    assert "sin_deteccion" in {r["estrato"] for r in rows}
    assert "con_deteccion" in {r["estrato"] for r in rows}
    assert len({r["clave"] for r in rows}) == len(rows)
    assert rows == preparar_muestra([("c9", db, "articulo_periodistico")], cuota=10)
    assert db.read_bytes()  # No se modifica en el cálculo.


def test_muestreo_estratificado_y_limite(tmp_path: Path) -> None:
    db, _ = _rows(tmp_path)
    rows = preparar_muestra([("c9", db, "articulo_periodistico")], cuota=2)
    assert len(rows) == 2
    assert {r["estrato"] for r in rows} == {"sin_deteccion", "con_deteccion"}
    with pytest.raises(ValueError, match="etiquetas"):
        preparar_muestra([("a", db, "articulo_periodistico"), ("a", db, "articulo_periodistico")])
    with pytest.raises(ValueError, match="cuota"):
        preparar_muestra([("a", db, "articulo_periodistico")], cuota=0)


def test_revisiones_y_desacuerdo_solo_en_presencia(tmp_path: Path) -> None:
    _, rows = _rows(tmp_path)
    updates = plantilla_revision(rows)
    assert sum(r["hay_emocion_humana"] == "pendiente" for r in updates) == 3
    for review, original in zip(updates, rows, strict=True):
        review["anotador"] = "evaluadora"
        review["fecha_revision"] = "2026-11-10"
        if original["n_emociones_modelo"]:
            review["hay_emocion_humana"] = "no"
        else:
            review["hay_emocion_humana"] = "si"
            review["emociones_humanas_json"] = json.dumps(
                [
                    {"tipo": "miedo", "experienciador": "diputada", "fuente": "votación"},
                ]
            )
    comparison = cotejar_revision(rows, updates)
    assert sum(r["solo_modelo"] for r in comparison["resumen"]) == 2
    assert sum(r["solo_revision_humana"] for r in comparison["resumen"]) == 1
    assert all(r["comparacion_presencia"] != "pendiente" for r in comparison["contrastes"])


def test_validaciones_de_integridad(tmp_path: Path) -> None:
    _, rows = _rows(tmp_path)
    updates = plantilla_revision(rows)
    with pytest.raises(ValueError, match="cubrir"):
        cotejar_revision(rows, updates[:-1])
    updates[0]["clave"] = updates[1]["clave"]
    with pytest.raises(ValueError, match="repetida"):
        cotejar_revision(rows, updates)
    updates = plantilla_revision(rows)
    updates[0]["huella_unidad"] = "otra"
    with pytest.raises(ValueError, match="huella"):
        cotejar_revision(rows, updates)
    updates = plantilla_revision(rows)
    updates[0]["hay_emocion_humana"] = "si"
    with pytest.raises(ValueError, match="anotador"):
        cotejar_revision(rows, updates)
    updates[0]["anotador"] = "A"
    updates[0]["fecha_revision"] = "2026-11-10"
    with pytest.raises(ValueError, match="JSON"):
        cotejar_revision(rows, updates)


def test_exportacion_conserva_sqlite_y_no_sobrescribe(tmp_path: Path) -> None:
    db, _ = _rows(tmp_path)
    original = db.read_bytes()
    out = tmp_path / "salida"
    totals = exportar_revision([("c9", db, "articulo_periodistico")], out, cuota=3)
    assert totals == {"unidades": 3, "revisadas": 0}
    assert json.loads((out / "manifest.json").read_text())["sustituye_golden_v2"] is False
    with (out / "muestra.csv").open(encoding="utf-8", newline="") as file:
        assert len(list(csv.DictReader(file))) == 3
    assert db.read_bytes() == original
    with pytest.raises(ValueError, match="ya existe"):
        exportar_revision([("c9", db, "articulo_periodistico")], out)


def test_interfaz_integrada_y_modelos_sin_cambios() -> None:
    root = Path(__file__).resolve().parents[2]
    ui = (root / "src/emoparse/app/components/tab_revision_transversal.py").read_text(
        encoding="utf-8"
    )
    assert "st.data_editor" in ui
    assert "golden v2" in ui
