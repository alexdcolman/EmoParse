"""B1: migración aditiva, export y datos antiguos sin recodificación."""

from __future__ import annotations

import csv
import json
from pathlib import Path

from emoparse.io.exporters import export_emociones_csv
from emoparse.storage.db import Database
from emoparse.storage.emociones import EmocionesRepository
from emoparse.storage.models import RunContext, Versions
from emoparse.storage.runs import RunsRepository
from emoparse.storage.schema import CREATE_EMOCIONES


def _ctx() -> RunContext:
    return RunContext(
        run_id="b1",
        versions=Versions(knowledge="v19", prompt="v77", ontology="v31", schema="v56"),
    )


def _parents(db: Database, codigo: str) -> None:
    db.execute("INSERT INTO discursos (codigo, input) VALUES (?, ?)", (codigo, "{}"))
    db.execute("INSERT INTO frases (codigo, unit_idx, frase) VALUES (?, 0, ?)", (codigo, "Texto."))


def test_existing_db_keeps_old_mode_and_adds_nullable_estatuto(tmp_path: Path) -> None:
    db = Database(tmp_path / "antigua.sqlite")
    old_ddl = CREATE_EMOCIONES.replace(
        "    estatuto_realizacion    TEXT,          -- v2; NULL for historic rows\n", ""
    )
    assert "estatuto_realizacion" not in old_ddl
    db.execute(old_ddl)
    assert "estatuto_realizacion" not in {
        row["name"] for row in db.execute("PRAGMA table_info(emociones)")
    }
    runs = RunsRepository(db)
    runs.bootstrap(_ctx())
    runs.ensure_migrations()
    fields = {row["name"] for row in db.execute("PRAGMA table_info(emociones)")}
    assert "estatuto_realizacion" in fields
    _parents(db, "old")
    db.execute(
        "INSERT INTO emociones (codigo, frase_idx, emocion_idx, experienciador, "
        "experienciador_marca, tipo_emocion, fuente_marca, fuente_inferencia, modo_existencia) "
        "VALUES ('old',0,0,'yo','yo','miedo','x','x','potencial')"
    )
    row = db.execute("SELECT modo_existencia, estatuto_realizacion FROM emociones ").fetchone()
    assert row["modo_existencia"] == "potencial"
    assert row["estatuto_realizacion"] is None
    db.close_thread_connection()


def test_new_estatuto_and_hypothesis_export_separately(tmp_path: Path) -> None:
    db = Database(tmp_path / "nueva.sqlite")
    RunsRepository(db).bootstrap(_ctx())
    _parents(db, "d1")
    repo = EmocionesRepository(db)
    repo.upsert_emociones(
        [
            dict(
                codigo="d1",
                frase_idx=0,
                emocion_idx=0,
                experienciador="orador",
                experienciador_marca="yo",
                tipo_emocion="esperanza",
                fuente_marca="x",
                fuente_inferencia="x",
                estatuto_realizacion="realizada",
                tipo_configuracion="8",
            )
        ]
    )
    row = db.execute("SELECT modo_existencia, estatuto_realizacion FROM emociones").fetchone()
    assert row["modo_existencia"] == ""
    assert row["estatuto_realizacion"] == "realizada"
    db.execute(
        "UPDATE emociones SET caracterizacion_payload = ? WHERE codigo = 'd1'",
        (json.dumps({"hipotetica": True, "temporalidad": "futuro_historico"}),),
    )
    output = tmp_path / "emociones.csv"
    assert export_emociones_csv(db, output) == 1
    with output.open(encoding="utf-8", newline="") as handle:
        value = next(csv.DictReader(handle))
    assert value["estatuto_realizacion"] == "realizada"
    assert value["modo_existencia"] == ""
    assert value["caracterizacion__hipotetica"] == "True"
    db.close_thread_connection()
