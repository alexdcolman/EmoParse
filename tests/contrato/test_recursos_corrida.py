"""Texto de prompts, ontologías y heurísticas guardado en la corrida."""

from __future__ import annotations

import threading
from datetime import UTC, datetime
from pathlib import Path

import pytest

from emoparse.app import data
from emoparse.app.components.tab_prompts import comparar, diferencias
from emoparse.core.prompts import deixis as prompt_deixis
from emoparse.core.recursos import avisar, registrar
from emoparse.knowledge.loader import KnowledgeLoader
from emoparse.storage.db import Database
from emoparse.storage.models import RunContext
from emoparse.storage.recursos import RecursosRepository
from emoparse.storage.runs import RunsRepository


@pytest.fixture
def base(tmp_path: Path) -> Database:
    db = Database(tmp_path / "corrida.sqlite")
    RunsRepository(db).bootstrap(RunContext(run_id="corrida", started_at=datetime.now(UTC)))
    return db


def test_se_anota_lo_que_se_lee_aunque_ya_estuviera_en_memoria(tmp_path: Path) -> None:
    (tmp_path / "reglas.md").write_text("Regla uno", encoding="utf-8")
    loader = KnowledgeLoader(tmp_path)
    loader.load_heuristics("reglas.md")  # queda en caché, sin nadie escuchando

    with registrar() as usados:
        loader.load_heuristics("reglas.md")
        prompt_deixis.render_system()
        hilo = threading.Thread(target=avisar, args=("consulta", "sistema", "desde otro hilo"))
        hilo.start()
        hilo.join()

    textos = usados.textos()
    assert textos["heuristica", "reglas.md"] == "Regla uno"
    assert textos["plantilla", "deixis_system"]
    assert textos["consulta", "sistema"] == "desde otro hilo"
    avisar("heuristica", "tarde", "x")
    assert ("heuristica", "tarde") not in usados.textos()


def test_cada_texto_se_guarda_una_vez_y_los_cambios_quedan(base: Database) -> None:
    repo = RecursosRepository(base)
    repo.guardar("emotions", {("plantilla", "a"): "uno", ("consulta", "sistema"): "muestra 1"})
    repo.guardar("judge", {("plantilla", "a"): "uno"})
    repo.guardar("emotions", {("plantilla", "a"): "dos", ("consulta", "sistema"): "muestra 2"})

    recursos = data.get_recursos(base.path)
    plantillas = recursos[(recursos["stage"] == "emotions") & (recursos["tipo"] == "plantilla")]
    assert sorted(plantillas["texto"]) == ["dos", "uno"]
    assert recursos[recursos["tipo"] == "consulta"]["texto"].tolist() == ["muestra 2"]
    assert base.execute("SELECT COUNT(*) FROM recursos").fetchone()[0] == 3


def test_comparar_dos_corridas(base: Database) -> None:
    RecursosRepository(base).guardar(
        "emotions",
        {("plantilla", n): t for n, t in (("a", "igual"), ("b", "antes\nfin"), ("c", "sólo acá"))}
        | {("consulta", "sistema"): "no se compara"},
    )
    recursos = data.get_recursos(base.path)
    ajenos = recursos[recursos["nombre"] != "c"].copy()
    ajenos.loc[ajenos["nombre"] == "b", "texto"] = "después\nfin"

    tabla = comparar(recursos, ajenos)
    assert dict(zip(tabla["nombre"], tabla["estado"], strict=True)) == {
        "a": "igual",
        "b": "cambia",
        "c": "aca",
    }
    html = diferencias("antes\nfin", "después\nfin")
    assert "ep-dif-menos'>antes" in html and "ep-dif-mas'>después" in html


def test_una_corrida_anterior_no_tiene_textos(base: Database) -> None:
    base.execute("DROP TABLE stage_recursos")
    assert data.get_recursos(base.path).empty
