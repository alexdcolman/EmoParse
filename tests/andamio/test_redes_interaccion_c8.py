"""C8: aristas observadas, destinos ausentes, cruce semántico y exportación."""

from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path

import pytest

from emoparse.analysis.redes_interaccion import analizar_red, exportar_red


def _fixture(path: Path) -> None:
    con = sqlite3.connect(path)
    try:
        con.executescript("""
            CREATE TABLE runs(config TEXT, ontology_version TEXT, schema_version TEXT);
            CREATE TABLE discursos(codigo TEXT, input TEXT, metadata_payload TEXT,
                enunciation_payload TEXT);
            CREATE TABLE frases(codigo TEXT, unit_idx INTEGER, frase TEXT);
            CREATE TABLE emociones(codigo TEXT, frase_idx INTEGER, emocion_idx INTEGER,
                experienciador TEXT, tipo_emocion TEXT, tipo_emocion_canonico TEXT,
                normalize_emotions_version TEXT, modo_existencia TEXT,
                estatuto_realizacion TEXT, caracterizacion_payload TEXT);
            CREATE TABLE posts(post_id TEXT PRIMARY KEY, plataforma TEXT, autor_handle TEXT,
                texto TEXT, fecha TEXT, url TEXT, tipo TEXT, en_respuesta_a TEXT,
                cita_a TEXT, reposteo_a TEXT, es_repost_puro INTEGER);
        """)
        con.execute(
            "INSERT INTO runs VALUES (?,?,?)",
            (
                json.dumps({"_emoparse": {"genre": {"genre_id": "tuit"}}}),
                "v31",
                "v56",
            ),
        )
        posts = [
            (
                "a",
                "bluesky",
                "ana",
                "Defiendo la escuela",
                "2026-11-01",
                "https://bsky.app/post/a",
                "original",
                None,
                None,
                None,
                0,
            ),
            (
                "b",
                "bluesky",
                "bea",
                "Me preocupa el cierre",
                "2026-11-08",
                "https://bsky.app/post/b",
                "reply",
                "a",
                None,
                "externo",
                0,
            ),
            (
                "c",
                "bluesky",
                "ana",
                "",
                "2026-11-08",
                "https://bsky.app/post/c",
                "repost",
                None,
                None,
                "b",
                1,
            ),
            (
                "d",
                "bluesky",
                "cora",
                "Cita a Bea",
                "2026-11-08",
                "https://bsky.app/post/d",
                "quote",
                None,
                "b",
                None,
                0,
            ),
        ]
        con.executemany("INSERT INTO posts VALUES (?,?,?,?,?,?,?,?,?,?,?)", posts)
        for code, txt in (
            ("a", "Defiendo la escuela"),
            ("b", "Me preocupa el cierre"),
            ("d", "Cita a Bea"),
        ):
            con.execute(
                "INSERT INTO discursos VALUES (?,?,?,?)",
                (code, json.dumps({"fecha": "2026-11-08"}), "{}", "{}"),
            )
            con.execute("INSERT INTO frases VALUES (?,?,?)", (code, 0, txt))
        con.execute(
            "INSERT INTO emociones VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                "b",
                0,
                0,
                "yo",
                "preocupación",
                "preocupacion",
                "v1",
                "",
                "realizada",
                "{}",
            ),
        )
        con.commit()
    finally:
        con.close()


def _read(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as file:
        return list(csv.DictReader(file))


def _fake_c7(db: Path, folder: Path) -> None:
    folder.mkdir()
    (folder / "manifest.json").write_text(
        json.dumps(
            {
                "contrato": "C7-1",
                "origen": str(db.resolve()),
            }
        ),
        encoding="utf-8",
    )
    with (folder / "posiciones.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=(
                "clave",
                "codigo",
                "unidad_idx",
                "texto",
                "objeto",
                "orientacion",
                "voz",
                "tipo_voz",
                "evidencia",
                "revision_estado",
                "orientacion_revisada",
                "voz_revisada",
            ),
        )
        writer.writeheader()
        writer.writerow(
            {
                "clave": "p1",
                "codigo": "b",
                "unidad_idx": 0,
                "texto": "Me preocupa el cierre",
                "objeto": "educacion",
                "orientacion": "desfavorable",
                "voz": "bea",
                "tipo_voz": "enunciador",
                "evidencia": "Me preocupa el cierre",
                "revision_estado": "pendiente",
            }
        )


def test_enlaces_destinos_externos_y_repost_sin_texto(tmp_path: Path) -> None:
    db = tmp_path / "t.sqlite"
    _fixture(db)
    before = db.read_bytes()
    result = analizar_red(db)
    assert len(result["vinculos"]) == 4
    external = next(x for x in result["vinculos"] if x["post_destino"] == "externo")
    assert external["estado_destino"] == "no_capturado"
    assert external["cuenta_destino"] == ""
    assert external["n_relaciones_emocionales_origen"] == 1
    pure = next(x for x in result["vinculos"] if x["post_origen"] == "c")
    assert pure["repost_puro"] is True
    assert pure["origen_analizado"] is False
    assert pure["n_relaciones_emocionales_origen"] == ""
    assert result["cobertura"][1]["cantidad"] == 3
    assert result["cobertura"][3]["cantidad"] == 3
    assert result["cobertura"][4]["cantidad"] == 1
    assert sum(row["posts_observados"] for row in result["cuentas_semanas"]) == 4
    ana_semana = [
        r for r in result["cuentas_semanas"] if r["cuenta"] == "ana" and r["semana"] == "2026-W45"
    ]
    assert len(ana_semana) == 1
    assert ana_semana[0]["enlaces_recibidos_en_muestra"] == 1
    assert db.read_bytes() == before


def test_semana_con_interaccion_recibida_sin_post_propio(tmp_path: Path) -> None:
    db = tmp_path / "t.sqlite"
    _fixture(db)
    con = sqlite3.connect(db)
    con.execute("UPDATE posts SET fecha='2026-11-01' WHERE post_id='c'")
    con.commit()
    con.close()
    rows = analizar_red(db)["cuentas_semanas"]
    ana_week = next(r for r in rows if r["cuenta"] == "ana" and r["semana"] == "2026-W45")
    assert ana_week["posts_observados"] == 0
    assert ana_week["enlaces_recibidos_en_muestra"] == 1


def test_cruce_c7_con_revision_y_texto_verificado(tmp_path: Path) -> None:
    db = tmp_path / "t.sqlite"
    _fixture(db)
    folder = tmp_path / "c7"
    _fake_c7(db, folder)
    table = analizar_red(db, c7=folder)
    assert len(table["vinculos_posicionamientos"]) == 2  # b reply y b repost
    assert {row["cuenta_destino"] for row in table["vinculos_posicionamientos"]} == {"", "ana"}
    reviews = tmp_path / "revision.csv"
    reviews.write_text(
        "clave,decision,orientacion_revisada,voz_revisada,nota_revision\n"
        "p1,modificar,favorable,bea,Texto revisado\n",
        encoding="utf-8",
    )
    revised = analizar_red(db, c7=folder, revision=reviews)
    assert {row["orientacion"] for row in revised["vinculos_posicionamientos"]} == {"favorable"}
    assert {row["revision_estado"] for row in revised["vinculos_posicionamientos"]} == {
        "modificada"
    }
    reviews.write_text(
        "clave,decision,orientacion_revisada,voz_revisada,nota_revision\np1,rechazar,,,\n",
        encoding="utf-8",
    )
    assert analizar_red(db, c7=folder, revision=reviews)["vinculos_posicionamientos"] == []
    (folder / "manifest.json").write_text(json.dumps({"contrato": "C7-1", "origen": "otra"}))
    with pytest.raises(ValueError, match="esta SQLite"):
        analizar_red(db, c7=folder)


def test_exportacion_no_invasiva_y_columnas(tmp_path: Path) -> None:
    db = tmp_path / "t.sqlite"
    _fixture(db)
    out = tmp_path / "c8"
    assert exportar_red(db, out)["vinculos"] == 4
    assert len(_read(out / "cuentas_enlaces.csv")) == 4
    assert json.loads((out / "manifest.json").read_text())["contrato"] == "C8-1"
    with pytest.raises(ValueError, match="ya existe"):
        exportar_red(db, out)
    with pytest.raises(ValueError, match="requiere --c7"):
        analizar_red(db, revision=tmp_path / "algo.csv")


def test_ui_integrada_sin_alterar_pipeline() -> None:
    root = Path(__file__).resolve().parents[2]
    ui = (root / "src/emoparse/app/components/tab_redes_interaccion.py").read_text(encoding="utf-8")
    assert "analizar_red(" in ui
    assert "_posts.exportar(" in ui
