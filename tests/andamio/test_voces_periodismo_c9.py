"""C9: comillas, marcas, voces revisadas y conservación de SQLite."""

from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path

import pytest

from emoparse.analysis.voces_periodismo import (
    analizar_voces,
    aplicar_revisiones,
    detectar_citas,
    exportar_voces,
    localizar_marca,
)


def _fixture(path: Path, *, genero: str = "articulo_periodistico") -> None:
    con = sqlite3.connect(path)
    try:
        con.executescript("""
            CREATE TABLE runs(config TEXT, ontology_version TEXT, schema_version TEXT);
            CREATE TABLE discursos(codigo TEXT, input TEXT, metadata_payload TEXT,
                enunciation_payload TEXT);
            CREATE TABLE frases(codigo TEXT, unit_idx INTEGER, frase TEXT);
            CREATE TABLE emociones(codigo TEXT, frase_idx INTEGER, emocion_idx INTEGER,
                experienciador TEXT, experienciador_marca TEXT, fuente_marca TEXT,
                fuente_inferencia TEXT, tipo_emocion TEXT, tipo_emocion_canonico TEXT,
                normalize_emotions_version TEXT, modo_existencia TEXT,
                estatuto_realizacion TEXT, caracterizacion_payload TEXT);
        """)
        con.execute(
            "INSERT INTO runs VALUES (?,?,?)",
            (
                json.dumps({"_emoparse": {"genre": {"genre_id": genero}}}),
                "v30",
                "v55",
            ),
        )
        con.execute(
            "INSERT INTO discursos VALUES (?,?,?,?)",
            (
                "nota1",
                json.dumps(
                    {
                        "titulo": "Una nota",
                        "url": "https://ejemplo.test/nota1",
                        "fuente": "Medio A",
                        "autoria": ["Periodista A"],
                    }
                ),
                "{}",
                json.dumps({"enunciador": "Periodista A"}),
            ),
        )
        con.execute(
            "INSERT INTO discursos VALUES (?,?,?,?)",
            (
                "nota2",
                json.dumps({"titulo": "Otra", "fuente": "Medio B", "autoria": []}),
                "{}",
                "{}",
            ),
        )
        con.executemany(
            "INSERT INTO frases VALUES (?,?,?)",
            [
                (
                    "nota1",
                    0,
                    "La diputada dijo: “Tengo miedo”. La crónica la describe con preocupación.",
                ),
                ("nota1", 1, "Luego hubo votación."),
                ("nota2", 0, "El informe afirma: «Estoy cansada»."),
            ],
        )
        con.executemany(
            "INSERT INTO emociones VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                (
                    "nota1",
                    0,
                    0,
                    "diputada",
                    "Tengo miedo",
                    "la votación",
                    "votación",
                    "miedo",
                    "miedo",
                    "v1",
                    "",
                    "realizada",
                    json.dumps({"tipo_atribucion": "hetero_atribucion"}),
                ),
                (
                    "nota1",
                    0,
                    1,
                    "diputada",
                    "preocupación",
                    "la votación",
                    "votación",
                    "preocupación",
                    "preocupación",
                    "v1",
                    "",
                    "realizada",
                    json.dumps({"tipo_atribucion": "hetero_atribucion"}),
                ),
                (
                    "nota2",
                    0,
                    0,
                    "yo",
                    "Estoy cansada",
                    "el informe",
                    "informe",
                    "cansancio",
                    "cansancio",
                    "v1",
                    "",
                    "realizada",
                    "{}",
                ),
            ],
        )
        con.commit()
    finally:
        con.close()


def _csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def test_citas_y_marcas_literales_sin_atribucion_automatica() -> None:
    text = 'Narrador “Quiero salir” y «Tengo miedo»; fuera, "Ya voy".'
    quotes = detectar_citas(text)
    assert [q["cita_literal"] for q in quotes] == ["Quiero salir", "Tengo miedo", "Ya voy"]
    assert localizar_marca(text, "Tengo miedo", quotes) == ("en_cita_literal", "1")
    assert localizar_marca(text, "fuera", quotes) == ("fuera_de_cita", "")
    assert localizar_marca(text, "inexistente", quotes) == ("marca_no_localizada", "")
    assert localizar_marca(text, "", quotes) == ("sin_marca", "")
    assert localizar_marca('"pensó" y pensó', "pensó", detectar_citas('"pensó" y pensó')) == (
        "ambigua",
        "0",
    )


def test_matrices_y_denominadores_con_textos_reales(tmp_path: Path) -> None:
    db = tmp_path / "periodismo.sqlite"
    _fixture(db)
    original = db.read_bytes()
    data = analizar_voces(db)
    assert len(data["documentos"]) == 2
    assert len(data["citas"]) == 2
    assert len(data["atribuciones"]) == 3
    assert len(data["revisiones"]) == 3
    doc = next(d for d in data["documentos"] if d["codigo"] == "nota1")
    assert doc["unidades"] == 2
    assert doc["unidades_con_citas"] == 1
    assert doc["emociones"] == 2
    assert doc["marcas_emocionales_en_citas"] == 1
    assert doc["marcas_fuera_de_citas"] == 1
    assert doc["autor_declarado"] == "Periodista A"
    assert all(r["revision_estado"] == "pendiente" for r in data["atribuciones"])
    assert data["voces_validadas"] == []
    assert db.read_bytes() == original


def test_revision_externa_con_evidencia_y_citas(tmp_path: Path) -> None:
    db = tmp_path / "periodismo.sqlite"
    _fixture(db)
    data = analizar_voces(db)
    reviews = data["revisiones"]
    reviews[0]["decision"] = "validar"
    reviews[0]["voz_clase"] = "cita_directa"
    reviews[0]["voz_nombre"] = "diputada"
    reviews[0]["evidencia_voz"] = "Tengo miedo"
    reviews[1]["decision"] = "validar"
    reviews[1]["voz_clase"] = "redaccion"
    reviews[1]["voz_nombre"] = "Periodista A"
    reviews[1]["evidencia_voz"] = "la describe con preocupación"
    reviews[2]["decision"] = "rechazar"
    validated = aplicar_revisiones(data["atribuciones"], reviews)
    assert [r["revision_estado"] for r in validated] == ["validada", "validada", "rechazada"]
    reviewed = analizar_voces(db, revisiones=reviews)
    assert len(reviewed["voces_validadas"]) == 2
    assert sum(r["voces_validadas"] for r in reviewed["documentos"]) == 2
    assert sum(r["emociones_rechazadas_para_voz"] for r in reviewed["documentos"]) == 1
    before = db.read_bytes()
    revision_path = tmp_path / "revisiones.csv"
    with revision_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=tuple(reviews[0]))
        writer.writeheader()
        writer.writerows(reviews)
    out = tmp_path / "resultado"
    assert exportar_voces(db, out, revision=revision_path)["voces_validadas"] == 2
    assert json.loads((out / "manifest.json").read_text())["contrato"] == "C9-1"
    assert len(_csv(out / "documentos.csv")) == 2
    assert [row["decision"] for row in _csv(out / "revisiones.csv")] == [
        "validar",
        "validar",
        "rechazar",
    ]
    assert len(_csv(out / "citas.csv")) == 2
    assert db.read_bytes() == before
    with pytest.raises(ValueError, match="ya existe"):
        exportar_voces(db, out)


def test_revisiones_erroneas_se_rechazan_antes_de_exportar(tmp_path: Path) -> None:
    db = tmp_path / "periodismo.sqlite"
    _fixture(db)
    data = analizar_voces(db)
    r = data["revisiones"]
    r[0]["decision"] = "validar"
    r[0]["voz_clase"] = "cita_directa"
    r[0]["voz_nombre"] = "diputada"
    r[0]["evidencia_voz"] = "preocupación"
    with pytest.raises(ValueError, match="entre comillas"):
        aplicar_revisiones(data["atribuciones"], r)
    r[0]["evidencia_voz"] = "Tengo miedo"
    r[0]["huella_unidad"] = "hash_anterior"
    with pytest.raises(ValueError, match="versión distinta"):
        aplicar_revisiones(data["atribuciones"], r)
    r[0]["huella_unidad"] = data["atribuciones"][0]["huella_unidad"]
    with pytest.raises(ValueError, match="una fila"):
        aplicar_revisiones(data["atribuciones"], r[:-1])
    r[1]["clave"] = r[0]["clave"]
    with pytest.raises(ValueError, match="repetidas"):
        aplicar_revisiones(data["atribuciones"], r)


def test_genero_incompatible_rechazado(tmp_path: Path) -> None:
    db = tmp_path / "tuit.sqlite"
    _fixture(db, genero="tuit")
    with pytest.raises(ValueError, match="periodísticos"):
        analizar_voces(db)


def test_integracion_ui_y_ausencia_de_cambios_pipeline() -> None:
    root = Path(__file__).resolve().parents[2]
    ui = (root / "src/emoparse/app/components/tab_voces_periodismo.py").read_text(encoding="utf-8")
    assert "st.data_editor" in ui
    assert "aplicar_revisiones" in ui
