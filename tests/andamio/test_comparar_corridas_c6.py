"""C6: comparación de resultados por corrida, cuenta y unidad textual."""

from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path

import pytest

from emoparse.analysis.comparar_corridas import (
    Corrida,
    comparar,
    exportar_comparacion,
    parsear_corrida,
)


def _base(path: Path, *, change: bool = False, genre: str = "tuit", extra: bool = False) -> None:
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
            CREATE TABLE judgments(codigo TEXT, frase_idx INTEGER, emocion_idx INTEGER,
                coherente INTEGER, judge_error TEXT, sugerencias TEXT);
            CREATE TABLE validation_issues(codigo TEXT, frase_idx INTEGER, emocion_idx INTEGER,
                validator_id TEXT);
            CREATE TABLE posts(post_id TEXT, autor_handle TEXT, fecha TEXT, url TEXT);
        """)
        con.execute(
            "INSERT INTO runs VALUES (?,?,?)",
            (json.dumps({"_emoparse": {"genre": {"genre_id": genre}}}), "v31", "v56"),
        )
        for code, date, text in [
            ("a", "2026-11-01", "Estoy alegre con la escuela"),
            ("b", "2026-11-08", "No hubo respuesta"),
        ] + ([("c", "2026-11-08", "La escuela sigue abierta")] if extra else []):
            if change and code == "a":
                text = "Estoy triste con la escuela"
            con.execute(
                "INSERT INTO discursos VALUES (?,?,?,?)",
                (code, json.dumps({"fecha": date}), "{}", "{}"),
            )
            con.execute("INSERT INTO frases VALUES (?,?,?)", (code, 0, text))
            con.execute(
                "INSERT INTO posts VALUES (?,?,?,?)",
                (code, "uno.bsky.social", date, "https://bsky.app/post/" + code),
            )
        con.execute(
            "INSERT INTO emociones VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                "a",
                0,
                0,
                "Yo",
                "alegría",
                "alegria",
                "v1",
                "",
                "realizada",
                json.dumps({"foria": "euforico", "tipo_atribucion": "auto_atribucion"}),
            ),
        )
        con.commit()
    finally:
        con.close()


def test_cotejo_igual_y_periodos(tmp_path: Path) -> None:
    a, b = tmp_path / "a.sqlite", tmp_path / "b.sqlite"
    _base(a)
    _base(b)
    old = a.read_bytes()
    result = comparar([Corrida("primera", a), Corrida("segunda", b)], {"educacion": ("escuela",)})
    assert len(result["corridas"]) == 2
    assert len(result["cuentas_periodos"]) == 4
    assert len(result["cuentas_temas_periodos"]) == 2
    assert result["pares_corridas"][0]["misma_cobertura_textual"] == "true"
    assert result["pares_corridas"][0]["acuerdo_presencia_emocion"] == "1.000000"
    assert len(result["cotejo_unidades"]) == 2
    assert result["corridas"][0]["tasa_normalizacion"] == "1.000000"
    assert a.read_bytes() == old


def test_distinto_texto_no_se_coteja_y_coberturas(tmp_path: Path) -> None:
    a, b = tmp_path / "a.sqlite", tmp_path / "b.sqlite"
    _base(a)
    _base(b, change=True, extra=True)
    result = comparar([Corrida("a", a), Corrida("b", b)])
    pair = result["pares_corridas"][0]
    assert pair["textos_distintos"] == 1
    assert pair["solo_b"] == 1
    assert pair["textos_identicos"] == 1
    assert pair["misma_cobertura_textual"] == "false"
    assert [x["codigo_a"] for x in result["cotejo_unidades"]] == ["b"]


def test_distintos_generos_no_se_cotejan(tmp_path: Path) -> None:
    a, b = tmp_path / "a.sqlite", tmp_path / "b.sqlite"
    _base(a)
    _base(b, genre="articulo_periodistico")
    pair = comparar([Corrida("a", a), Corrida("b", b)])["pares_corridas"][0]
    assert pair["identificadores_compartidos"] == 0
    assert pair["acuerdo_presencia_emocion"] == ""
    assert pair["misma_cobertura_textual"] == "false"


def test_exportacion_no_sobrescribe_y_nombres(tmp_path: Path) -> None:
    a, b = tmp_path / "a.sqlite", tmp_path / "b.sqlite"
    _base(a)
    _base(b)
    out = tmp_path / "salida"
    counts = exportar_comparacion([Corrida("a", a), Corrida("b", b)], out)
    assert len(counts) == 6
    with (out / "pares_corridas.csv").open(encoding="utf-8", newline="") as fh:
        assert next(csv.DictReader(fh))["misma_cobertura_textual"] == "true"
    with pytest.raises(ValueError, match="no está vacía"):
        exportar_comparacion([Corrida("a", a), Corrida("b", b)], out)
    with pytest.raises(ValueError, match="únicos"):
        comparar([Corrida("a", a), Corrida("a", b)])
    assert parsear_corrida(f"A={a}").nombre == "A"
    with pytest.raises(ValueError):
        parsear_corrida("sin_igual")
