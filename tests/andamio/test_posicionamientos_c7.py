"""C7: posiciones atribuibles, evidencia, revisión y series sin contaminar emociones."""

from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path

import pytest

from emoparse.analysis.posicionamientos import (
    Objeto,
    Posicion,
    RespuestaPosiciones,
    _objetos,
    _series,
    _series_voces,
    consolidar,
    inferir,
    validar_revisiones,
)
from emoparse.core.backend.base import LLMResponse, TokenUsage
from emoparse.core.grammar import schema_to_gbnf


class FakeBackend:
    alias = "modelo-falso"

    def __init__(self, *, bad: bool = False) -> None:
        self.bad = bad
        self.calls: list[str] = []

    def healthcheck(self) -> bool:
        return True

    def generate(self, system: str, user: str, **kwargs: object) -> LLMResponse:
        self.calls.append(user)
        assert "no estados mentales" not in system
        assert kwargs["schema"] is RespuestaPosiciones
        if "defiendo la escuela" in user:
            proposals = [
                Posicion(
                    orientacion="favorable",
                    voz="Yo",
                    tipo_voz="enunciador",
                    evidencia="defiendo la escuela",
                    marca_voz="",
                    justificacion="La defiende explícitamente.",
                )
            ]
        elif "La senadora rechazó" in user:
            proposals = [
                Posicion(
                    orientacion="desfavorable",
                    voz="la senadora",
                    tipo_voz="voz_citada",
                    evidencia="rechazó",
                    marca_voz="La senadora",
                    justificacion="El rechazo se atribuye a la senadora.",
                )
            ]
        elif self.bad:
            proposals = [
                Posicion(
                    orientacion="favorable",
                    voz="Yo",
                    tipo_voz="enunciador",
                    evidencia="frase inventada",
                    marca_voz="",
                    justificacion="Falta la marca.",
                )
            ]
        else:
            proposals = []
        return LLMResponse(
            parsed=RespuestaPosiciones(posiciones=proposals),
            raw="{}",
            usage=TokenUsage(100, 30),
            latency_ms=1.0,
            model_alias=self.alias,
            cache_hit=False,
            finish_reason="stop",
        )


def _fixture(path: Path, *, codes: tuple[str, ...] = ("a", "b", "c")) -> None:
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
            CREATE TABLE posts(post_id TEXT, autor_handle TEXT, fecha TEXT, url TEXT);
        """)
        con.execute(
            "INSERT INTO runs VALUES (?,?,?)",
            (
                json.dumps({"_emoparse": {"genre": {"genre_id": "tuit"}}}),
                "v31",
                "v56",
            ),
        )
        for code, original, text, dt in zip(
            codes,
            ("a", "b", "c"),
            (
                "Yo defiendo la escuela pública.",
                "La senadora rechazó la reforma educativa.",
                "Ayer llovió durante la clase.",
            ),
            ("2026-11-01", "2026-11-08", "2026-11-08"),
            strict=True,
        ):
            con.execute(
                "INSERT INTO discursos VALUES (?,?,?,?)",
                (
                    code,
                    json.dumps({"fecha": dt}),
                    "{}",
                    "{}",
                ),
            )
            con.execute("INSERT INTO frases VALUES (?,?,?)", (code, 0, text))
            con.execute(
                "INSERT INTO posts VALUES (?,?,?,?)",
                (
                    code,
                    "cuenta.bsky.social",
                    dt,
                    "https://bsky.app/post/" + original,
                ),
            )
        con.commit()
    finally:
        con.close()


def _csv(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def test_esquema_apto_gbnf_y_objetos_explicitos() -> None:
    grammar = schema_to_gbnf(RespuestaPosiciones)
    assert "root ::=" in grammar
    assert r"\"posiciones\"" in grammar
    assert r"\"marca_voz\"" in grammar
    assert RespuestaPosiciones.model_validate_json('{"posiciones": []}').posiciones == []
    with pytest.raises(ValueError):
        RespuestaPosiciones.model_validate_json("{}")
    with pytest.raises(ValueError):
        Posicion.model_validate(
            {
                "orientacion": "favorable",
                "voz": "enunciador",
                "tipo_voz": "enunciador",
                "evidencia": "La defiendo",
                "justificacion": "Defensa explícita",
            }
        )
    assert _objetos(["escuela=política pública educativa"])[0].etiqueta == "escuela"
    with pytest.raises(ValueError):
        _objetos(["x=uno", "X=otro"])


def test_inferencia_independiente_con_evidencia_y_denominadores(tmp_path: Path) -> None:
    db = tmp_path / "r.sqlite"
    _fixture(db)
    before = db.read_bytes()
    out = tmp_path / "c7"
    fake = FakeBackend()
    count = inferir(db, out, [Objeto("educacion", "Política educativa")], fake)
    assert count == {"unidades": 3, "propuestas": 2, "errores": 0}
    assert len(fake.calls) == 3
    assert db.read_bytes() == before
    rows = _csv(out / "posiciones.csv")
    assert rows[0]["orientacion"] == "favorable"
    assert rows[1]["tipo_voz"] == "voz_citada"
    assert rows[1]["marca_voz"] == "La senadora"
    assert rows[1]["revision_estado"] == "pendiente"
    units = _csv(out / "unidades_evaluadas.csv")
    assert len(units) == 3
    assert units[-1]["resultado"] == "sin_posicionamiento"
    series = _csv(out / "series.csv")
    assert len(series) == 2
    assert sum(int(r["unidades_evaluadas"]) for r in series) == 3
    assert sum(int(r["posiciones"]) for r in series) == 2
    voices = _csv(out / "series_voces.csv")
    assert len(voices) == 2
    assert {row["tipo_voz"] for row in voices} == {"enunciador", "voz_citada"}
    assert all(r["cobertura"] == "solamente_unidades_procesadas_del_corpus" for r in series)
    with pytest.raises(ValueError, match="ya existe"):
        inferir(db, out, [Objeto("educacion", "Política educativa")], fake)


def test_evidencia_inventada_se_excluye_y_marca_error(tmp_path: Path) -> None:
    db = tmp_path / "r.sqlite"
    _fixture(db)
    out = tmp_path / "c7"
    result = inferir(db, out, [Objeto("educacion", "Política educativa")], FakeBackend(bad=True))
    assert result["errores"] == 1
    assert len(_csv(out / "posiciones.csv")) == 2
    assert _csv(out / "unidades_evaluadas.csv")[-1]["resultado"] == "error_evidencia"
    assert sum(int(r["errores"]) for r in _csv(out / "series.csv")) == 1
    assert json.loads((out / "manifest.json").read_text())["estado"] == "parcial"


def test_revision_humana_editable_sin_reinterpretacion_emocional(tmp_path: Path) -> None:
    db = tmp_path / "r.sqlite"
    _fixture(db)
    out = tmp_path / "c7"
    inferir(db, out, [Objeto("edu", "escuela")], FakeBackend())
    proposals = _csv(out / "posiciones.csv")
    accepted = validar_revisiones(
        proposals,
        [
            {"clave": proposals[0]["clave"], "decision": "aprobar"},
            {
                "clave": proposals[1]["clave"],
                "decision": "modificar",
                "orientacion_revisada": "ambivalente",
                "voz_revisada": "la senadora",
            },
        ],
    )
    assert accepted[0]["revision_estado"] == "aprobada"
    assert accepted[1]["orientacion_revisada"] == "ambivalente"
    summary = _series(_csv(out / "unidades_evaluadas.csv"), accepted)
    assert sum(row["ambivalentes"] for row in summary) == 1
    assert sum(row["desfavorables"] for row in summary) == 0
    voices = _series_voces(accepted)
    assert sum(v["ambivalentes"] for v in voices) == 1
    with pytest.raises(ValueError, match="orientación y voz"):
        validar_revisiones(proposals, [{"clave": proposals[0]["clave"], "decision": "modificar"}])
    with pytest.raises(ValueError, match="duplicada"):
        validar_revisiones(proposals, [{"clave": "otra", "decision": "aprobar"}])


def test_consolidar_capturas_repetidas_por_uri_y_revisiones(tmp_path: Path) -> None:
    db1, db2 = tmp_path / "a.sqlite", tmp_path / "b.sqlite"
    _fixture(db1)
    _fixture(db2, codes=("otro1", "otro2", "otro3"))
    a, b = tmp_path / "a", tmp_path / "b"
    inferir(db1, a, [Objeto("edu", "escuela")], FakeBackend())
    inferir(db2, b, [Objeto("edu", "escuela")], FakeBackend())
    reviews = _csv(a / "revisiones.csv")
    reviews[0]["decision"] = "rechazar"
    with (tmp_path / "revision.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(reviews[0]))
        writer.writeheader()
        writer.writerows(reviews)
    with pytest.raises(ValueError, match="incompatibles"):
        consolidar([a, b], tmp_path / "incompatible", {a: tmp_path / "revision.csv"})
    result = consolidar([a, b], tmp_path / "unidas")
    assert result == {"unidades": 3, "propuestas": 2, "series": 2}
    assert sum(int(x["unidades_evaluadas"]) for x in _csv(tmp_path / "unidas/series.csv")) == 3
    assert db1.is_file() and db2.is_file()


def test_vista_c7_conectada_y_aislamiento_llm() -> None:
    root = Path(__file__).resolve().parents[2]
    c7 = (root / "src/emoparse/app/components/tab_posicionamientos.py").read_text(encoding="utf-8")
    assert "validar_revisiones" in c7
    assert "st.data_editor" in c7
