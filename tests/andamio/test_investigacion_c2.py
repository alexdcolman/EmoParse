"""Contratos exploratorios de la capa de investigación sin llamadas LLM."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

import pytest

from emoparse.analysis.investigacion import analizar, exportar, parsear_temas


def _sample(path: Path, genre: str = "tuit", modern: bool = True) -> None:
    db = sqlite3.connect(path)
    try:
        db.executescript("""
            CREATE TABLE runs (config TEXT, ontology_version TEXT, schema_version TEXT);
            CREATE TABLE discursos (codigo TEXT, input TEXT, metadata_payload TEXT,
               enunciation_payload TEXT);
            CREATE TABLE frases (codigo TEXT, unit_idx INTEGER, frase TEXT);
            CREATE TABLE emociones (codigo TEXT, frase_idx INTEGER, emocion_idx INTEGER,
               experienciador TEXT, tipo_emocion TEXT, tipo_emocion_canonico TEXT,
               normalize_emotions_version TEXT, modo_existencia TEXT,
               estatuto_realizacion TEXT, caracterizacion_payload TEXT);
            CREATE TABLE judgments (codigo TEXT, frase_idx INTEGER, emocion_idx INTEGER,
               coherente INTEGER, judge_error TEXT, sugerencias TEXT);
            CREATE TABLE validation_issues (codigo TEXT, frase_idx INTEGER, emocion_idx INTEGER,
               validator_id TEXT);
            CREATE TABLE posts (post_id TEXT, autor_handle TEXT, fecha TEXT, url TEXT);
        """)
        db.execute(
            "INSERT INTO runs VALUES (?,?,?)",
            (json.dumps({"_emoparse": {"genre": {"genre_id": genre}}}), "v31", "v56"),
        )
        docs = [
            ("a", "2026-11-09", "La escuela funciona. Milei está contento", "uno.bsky.social"),
            ("b", "2026-11-09", "En la universidad no hubo respuestas", "uno.bsky.social"),
            ("c", "2026-11-16", "No habla de escuelas", "dos.bsky.social"),
        ]
        for code, dt, phrase, author in docs:
            db.execute(
                "INSERT INTO discursos VALUES (?,?,?,?)",
                (code, json.dumps({"titulo": "Demo", "fecha": dt}), "{}", "{}"),
            )
            db.execute("INSERT INTO frases VALUES (?,?,?)", (code, 0, phrase))
            db.execute(
                "INSERT INTO posts VALUES (?,?,?,?)",
                (code, author, dt, "https://example.org/" + code),
            )
        db.execute(
            "INSERT INTO emociones VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                "a",
                0,
                0,
                "Milei",
                "alegría",
                "alegria",
                "v31",
                "" if modern else "realizada",
                "realizada" if modern else None,
                json.dumps(
                    {
                        "foria": "euforico",
                        "hipotetica": False,
                        "tipo_atribucion": "hetero_atribucion",
                    }
                )
                if modern
                else "{}",
            ),
        )
        db.execute("INSERT INTO judgments VALUES (?,?,?,?,?,?)", ("a", 0, 0, 0, None, "[]"))
        db.commit()
    finally:
        db.close()


def test_integracion_temas_cuentas_y_denominadores(tmp_path: Path) -> None:
    db = tmp_path / "run.sqlite"
    _sample(db)
    matrices = analizar(db, temas=parsear_temas(["educacion=escuela,universidad", "milei=Milei"]))
    assert len(matrices["unidades"]) == 3
    assert len(matrices["relaciones_emocionales"]) == 1
    assert (
        len(matrices["asignaciones_temas"]) == 3
    )  # a dos temas, b uno; c usa el plural (sin equivalencia automática)
    theme = next(r for r in matrices["temas"] if r["tema"] == "educacion")
    assert theme["n_unidades"] == 2
    assert theme["n_relaciones"] == 1
    assert len(matrices["cuentas_temas_semanas"]) == 2
    assert len(matrices["referentes_roles"]) == 1
    assert matrices["referentes_roles"][0]["resolucion"] == "texto_no_resuelto"
    assert matrices["relaciones_emocionales"][0]["hipotetica"] == "false"


def test_temas_no_son_substrings_ni_stance(tmp_path: Path) -> None:
    db = tmp_path / "r.sqlite"
    _sample(db)
    a = analizar(db, temas={"es": ("es",), "escuela": ("escuela",)})
    assert all(x["tema"] != "es" for x in a["asignaciones_temas"])
    assert len([x for x in a["asignaciones_temas"] if x["tema"] == "escuela"]) == 1
    assert "posicionamiento" not in a["relaciones_emocionales"][0]


def test_modern_history_separados(tmp_path: Path) -> None:
    db = tmp_path / "r.sqlite"
    _sample(db, modern=False)
    row = analizar(db)["relaciones_emocionales"][0]
    assert row["estatuto_realizacion"] == ""
    assert row["modo_existencia_historico"] == "realizada"
    assert row["hipotetica"] == ""


def test_genero_desde_snapshot_no_desde_tabla_posts(tmp_path: Path) -> None:
    db = tmp_path / "r.sqlite"
    _sample(db, genre="articulo_periodistico")
    m = analizar(db)
    assert m["documentos"][0]["genero"] == "articulo_periodistico"
    assert m["cuentas_semanas"] == []


def test_solo_lectura_y_no_sobrescribe(tmp_path: Path) -> None:
    db = tmp_path / "r.sqlite"
    _sample(db)
    before = db.read_bytes()
    out = tmp_path / "out"
    exportar(db, out, temas={"e": ("escuela",)})
    assert db.read_bytes() == before
    assert len(list(out.glob("*.csv"))) == 10
    assert (out / "perfiles_publicos.csv").is_file()
    with pytest.raises(ValueError, match="no está vacía"):
        exportar(db, out)


def test_errores_temas_y_db(tmp_path: Path) -> None:
    for values in (["mal"], ["=texto"], ["duplicado=x", "duplicado=y"]):
        with pytest.raises(ValueError):
            parsear_temas(values)
    with pytest.raises(ValueError, match="No existe"):
        analizar(tmp_path / "nonexistent.sqlite")
