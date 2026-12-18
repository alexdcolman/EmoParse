"""Contratos deterministas C7-CX1: voces, objetos abiertos y no propagación."""

from __future__ import annotations

import csv
import json
import sqlite3
from pathlib import Path

import pandas as pd

from emoparse.analysis.investigacion import leer_matrices
from emoparse.analysis.normalizacion_objetos_c7 import candidatos_normalizacion
from emoparse.analysis.polifonia_c7 import (
    SISTEMA_POLIFONIA,
    RespuestaPolifoniaC7,
    RespuestaPolifoniaC7P6,
    TramoVozC7,
    resolver_marca,
    resolver_marca_p7,
    validar_tramo,
)
from emoparse.analysis.posicionamientos_abiertos import (
    PERFILES_C7,
    SISTEMA_POSICIONES,
    VERSION_PROMPT,
    VERSION_PROMPT_CORREGIDO,
    VERSION_PROMPT_EJEMPLOS,
    VERSION_PROMPT_HEURISTICAS,
    VERSION_PROMPT_INTEGRADO,
    VERSION_PROMPT_INTEGRADO_EJEMPLOS,
    VERSION_PROMPT_P8,
    VERSION_SCHEMA,
    VERSION_SCHEMA_INTEGRADO,
    PosicionAbierta,
    RespuestaPosicionesAbiertas,
    _marcos,
    inferir_abierto,
    sistemas_perfil,
)
from emoparse.core.backend.base import LLMResponse, TokenUsage
from emoparse.core.grammar import schema_to_gbnf


def _fixture(db: Path) -> None:
    with sqlite3.connect(db) as con:
        con.executescript("""
            CREATE TABLE runs(config TEXT, ontology_version TEXT, schema_version TEXT);
            CREATE TABLE discursos(
                codigo TEXT, input TEXT, metadata_payload TEXT,
                enunciation_payload TEXT, summarizer_payload TEXT
            );
            CREATE TABLE frases(codigo TEXT, unit_idx INTEGER, frase TEXT);
            CREATE TABLE emociones(
                codigo TEXT, frase_idx INTEGER, emocion_idx INTEGER,
                experienciador TEXT, tipo_emocion TEXT, tipo_emocion_canonico TEXT,
                normalize_emotions_version TEXT, modo_existencia TEXT,
                estatuto_realizacion TEXT, caracterizacion_payload TEXT
            );
            CREATE TABLE posts(
                post_id TEXT, autor_handle TEXT, fecha TEXT, url TEXT,
                en_respuesta_a TEXT, cita_a TEXT
            );
        """)
        con.execute(
            "INSERT INTO runs VALUES(?,?,?)",
            (json.dumps({"_emoparse": {"genre": {"genre_id": "tuit"}}}), "v1", "v1"),
        )
        for code, text, parent, author in (
            ("a", "La reforma educativa es indispensable.", "", "a.example"),
            ("b", "La senadora afirmó: 'La reforma educativa es injusta'.", "a", "b.example"),
            ("c", "Hoy llovió en la ciudad.", "", "c.example"),
        ):
            con.execute(
                "INSERT INTO discursos VALUES(?,?,?,?,?)",
                (
                    code,
                    "{}",
                    '{"tipo_discurso":"politico"}',
                    '{"enunciador":"cuenta pública"}',
                    '{"resumen_global":"Debate educativo."}',
                ),
            )
            con.execute("INSERT INTO frases VALUES(?,?,?)", (code, 0, text))
            con.execute(
                "INSERT INTO posts VALUES(?,?,?,?,?,?)",
                (code, author, "2026-11-16", f"https://ejemplo.test/{code}", parent, ""),
            )


class FakeBackend:
    alias = "modelo-falso"

    def __init__(self) -> None:
        self.requests: list[tuple[str, str]] = []

    def healthcheck(self) -> bool:
        return True

    def generate(self, system: str, user: str, **kwargs: object) -> LLMResponse:
        self.requests.append((system, user))
        schema = kwargs.get("schema")
        if schema in (RespuestaPolifoniaC7, RespuestaPolifoniaC7P6):
            if "La senadora afirmó:" in user:
                parsed = RespuestaPolifoniaC7(
                    voces=[
                        TramoVozC7(
                            fragmento="La reforma educativa es injusta",
                            voz="senadora",
                            tipo_voz="voz_citada",
                            marca_atribucion="La senadora afirmó",
                            procedencia_marca="unidad",
                            relacion_enunciador="reproduccion",
                        )
                    ]
                )
            else:
                parsed = RespuestaPolifoniaC7(voces=[])
        elif schema is RespuestaPosicionesAbiertas:
            if "La senadora afirmó:" in user:
                parsed = RespuestaPosicionesAbiertas(
                    posiciones=[
                        PosicionAbierta(
                            voz_ref="V1",
                            objeto_raw="reforma educativa",
                            ancla_objeto="reforma educativa",
                            evidencia="La reforma educativa es injusta",
                            justificacion="La senadora rechaza la reforma.",
                            orientacion="desfavorable",
                        )
                    ]
                )
            else:
                parsed = RespuestaPosicionesAbiertas(posiciones=[])
        else:
            raise AssertionError(f"Schema inesperado: {schema}")
        if schema is RespuestaPolifoniaC7P6:
            parsed = RespuestaPolifoniaC7P6.model_validate(parsed.model_dump())
        return LLMResponse(
            parsed=parsed,
            raw=parsed.model_dump_json(),
            usage=TokenUsage(100, 50),
            latency_ms=1.0,
            model_alias=self.alias,
            cache_hit=False,
            finish_reason="stop",
        )


class ControlledBackend(FakeBackend):
    def __init__(
        self, voice_results: list[TramoVozC7], position_results: list[PosicionAbierta]
    ) -> None:
        super().__init__()
        self.voice_results = voice_results
        self.position_results = position_results

    def generate(self, system: str, user: str, **kwargs: object) -> LLMResponse:
        self.requests.append((system, user))
        schema = kwargs.get("schema")
        if schema in (RespuestaPolifoniaC7, RespuestaPolifoniaC7P6):
            parsed = RespuestaPolifoniaC7(voces=self.voice_results)
        elif schema is RespuestaPosicionesAbiertas:
            parsed = RespuestaPosicionesAbiertas(posiciones=self.position_results)
        else:
            raise AssertionError(f"Schema inesperado: {schema}")
        if schema is RespuestaPolifoniaC7P6:
            parsed = RespuestaPolifoniaC7P6.model_validate(parsed.model_dump())
        return LLMResponse(
            parsed=parsed,
            raw=parsed.model_dump_json(),
            usage=TokenUsage(100, 50),
            latency_ms=1.0,
            model_alias=self.alias,
            cache_hit=False,
            finish_reason="stop",
        )


def _rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


def test_c7_cx1_conserva_sqlite_y_no_fuerza_objeto(tmp_path: Path) -> None:
    db = tmp_path / "corpus.sqlite"
    _fixture(db)
    original = db.read_bytes()
    backend = FakeBackend()
    output = tmp_path / "resultado"
    report = inferir_abierto(db, output, backend)
    assert report == {"unidades": 3, "posiciones": 1, "voces": 1, "incidencias": 0}
    assert db.read_bytes() == original
    positions = _rows(output / "posiciones_abiertas.csv")
    assert len(positions) == 1
    assert positions[0]["objeto_raw"] == "reforma educativa"
    assert positions[0]["tipo_voz"] == "voz_citada"
    assert positions[0]["voz_ref"] == "V1"
    assert positions[0]["voz"] == "senadora"
    assert positions[0]["marca_voz"] == "La senadora afirmó"
    assert _rows(output / "polifonia.csv")[0]["voz_ref"] == "V1"
    assert "gobierno_milei" not in (output / "solicitudes.jsonl").read_text(encoding="utf-8")
    assert len(backend.requests) == 6
    # El padre contextual no se convierte en texto de la unidad actual.
    child_request = next(user for _, user in backend.requests if "La senadora afirmó:" in user)
    assert "respuesta_a @a.example" in child_request
    assert "Debate educativo" in child_request
    assert "sin_resumen_previo" not in _rows(output / "unidades_evaluadas.csv")[0]["resumen"]
    assert _rows(output / "objetos_normalizacion.csv")[0]["referente_canonico"] == ""


def test_seleccion_solo_infiere_unidad_con_documento_completo(tmp_path: Path) -> None:
    db = tmp_path / "corpus.sqlite"
    _fixture(db)
    with sqlite3.connect(db) as con:
        con.execute(
            "INSERT INTO frases VALUES(?,?,?)",
            ("a", 1, "La medida requiere un debate público."),
        )
    backend = FakeBackend()
    report = inferir_abierto(
        db,
        tmp_path / "resultados",
        backend,
        selected_keys={("a", 1)},
    )
    assert report["unidades"] == 1
    assert len(backend.requests) == 2
    assert "La reforma educativa es indispensable" not in backend.requests[0][1]
    # En tuit, la publicación previa no se introduce como frase contigua.


def test_polifonia_exige_marcas_verificables() -> None:
    raw = TramoVozC7(
        fragmento="lo rechazo",
        voz="la ministra",
        tipo_voz="voz_citada",
        marca_atribucion="la ministra dijo",
        procedencia_marca="contexto",
        relacion_enunciador="reproduccion",
    )
    assert validar_tramo(raw, "lo rechazo", "la ministra dijo") is None
    assert validar_tramo(raw, "lo rechazo", "el diputado dijo") == ("marca_no_literal_en_contexto")
    assert RespuestaPolifoniaC7(voces=[]).voces == []


def test_polifonia_resuelve_ausencia_y_procedencia_de_marca() -> None:
    own = TramoVozC7(
        fragmento="Rechazo la reforma",
        voz="autor",
        tipo_voz="enunciador",
        marca_atribucion="ausente",
        procedencia_marca="ausente",
        relacion_enunciador="propia",
    )
    corrected, state = resolver_marca(own, "Rechazo la reforma", "")
    assert state == "corregida"
    assert corrected.marca_atribucion == ""
    assert validar_tramo(corrected, "Rechazo la reforma", "") is None
    quoted = TramoVozC7(
        fragmento="La reforma es injusta",
        voz="senadora",
        tipo_voz="voz_citada",
        marca_atribucion="La senadora sostuvo",
        procedencia_marca="contexto",
        relacion_enunciador="reproduccion",
    )
    corrected, state = resolver_marca(
        quoted, "La senadora sostuvo: La reforma es injusta", "texto vecino"
    )
    assert state == "corregida"
    assert corrected.procedencia_marca == "unidad"
    assert validar_tramo(corrected, "La senadora sostuvo: La reforma es injusta", "") is None
    no_attribution = own.model_copy(
        update={"tipo_voz": "otro_actor", "relacion_enunciador": "reproduccion"}
    )
    corrected, _ = resolver_marca(no_attribution, "Rechazo la reforma", "")
    assert validar_tramo(corrected, "Rechazo la reforma", "") == "marca_declarada_ausente"


def test_prompt_abstencion_coincide_con_salida_estructurada() -> None:
    assert VERSION_PROMPT == "C7-OPEN-P4"
    assert VERSION_SCHEMA == "C7-OPEN-S2"
    assert '{"posiciones": []}' in SISTEMA_POSICIONES
    assert "Devolvé []" not in SISTEMA_POSICIONES
    assert list(PosicionAbierta.model_fields) == [
        "voz_ref",
        "objeto_raw",
        "ancla_objeto",
        "evidencia",
        "justificacion",
        "orientacion",
    ]
    assert "tipo_voz" not in PosicionAbierta.model_fields
    assert "marca_voz" not in PosicionAbierta.model_fields
    assert "voz" not in PosicionAbierta.model_fields
    grammar_rule = next(
        line
        for line in schema_to_gbnf(RespuestaPosicionesAbiertas).splitlines()
        if line.startswith("PosicionAbierta ::=")
    )
    assert grammar_rule.index(r"\"justificacion\"") < grammar_rule.index(r"\"orientacion\"")
    assert r"\"voz_ref\"" in grammar_rule
    assert r"\"tipo_voz\"" not in grammar_rule


def test_perfiles_experimentales_conservan_p4_y_no_cambian_schema() -> None:
    assert PERFILES_C7 == (
        "base",
        "heuristicas",
        "ejemplos",
        "integrado",
        "integrado_ejemplos",
        "integrado_corregido",
        "integrado_p8",
    )
    original = sistemas_perfil("base")
    assert original == (SISTEMA_POLIFONIA, SISTEMA_POSICIONES, VERSION_PROMPT)
    compact = sistemas_perfil("heuristicas")
    examples = sistemas_perfil("ejemplos")
    assert compact[2] == VERSION_PROMPT_HEURISTICAS
    assert examples[2] == VERSION_PROMPT_EJEMPLOS
    assert compact[0].startswith(original[0])
    assert compact[1].startswith(original[1])
    assert examples[0].startswith(compact[0])
    assert examples[1].startswith(compact[1])
    assert "relacion_enunciador=propia" in compact[0]
    assert "conducta futura" in compact[0]
    assert "orientacion califica el objeto escrito" in compact[1]
    assert "destino de fondos" in compact[1]
    assert "La portavoz dijo que la tarifa bajará" in examples[0]
    assert 'Salida: {"posiciones": []}' in examples[1]
    assert "Milei" not in compact[0] + compact[1] + examples[0] + examples[1]
    assert len(examples[0]) < 3900
    assert len(examples[1]) < 4400


def test_perfiles_se_registran_y_la_seleccion_no_altera_referencias(tmp_path: Path) -> None:
    db = tmp_path / "corpus.sqlite"
    _fixture(db)
    for perfil, version in (
        ("base", VERSION_PROMPT),
        ("heuristicas", VERSION_PROMPT_HEURISTICAS),
        ("ejemplos", VERSION_PROMPT_EJEMPLOS),
    ):
        backend = FakeBackend()
        salida = tmp_path / perfil
        result = inferir_abierto(db, salida, backend, perfil=perfil)
        assert result == {"unidades": 3, "posiciones": 1, "voces": 1, "incidencias": 0}
        manifest = json.loads((salida / "manifest.json").read_text(encoding="utf-8"))
        assert manifest["perfil"] == perfil
        assert manifest["prompt"] == version
        assert manifest["schema"] == VERSION_SCHEMA
        assert _rows(salida / "posiciones_abiertas.csv")[0]["voz_ref"] == "V1"
        assert backend.requests[0][0] == sistemas_perfil(perfil)[0]
        assert backend.requests[1][0] == sistemas_perfil(perfil)[1]


def test_p6_schema_excluye_relaciones_imposibles_antes_de_generar() -> None:
    import pytest
    from pydantic import ValidationError

    grammar = schema_to_gbnf(RespuestaPolifoniaC7P6)
    own = next(line for line in grammar.splitlines() if line.startswith("TramoPropioP6 ::="))
    foreign = next(line for line in grammar.splitlines() if line.startswith("TramoAjenoP6 ::="))
    assert r"\"relacion_enunciador\"" in own
    assert r'"\"propia\""' in own
    assert r'"\"adhesion\""' not in own
    assert r'"\"distanciamiento\""' not in own
    assert r'"\"propia\""' not in foreign
    sample = {
        "fragmento": "El informe fue publicado.",
        "voz": "enunciador",
        "tipo_voz": "enunciador",
        "marca_atribucion": "",
        "procedencia_marca": "ausente",
        "relacion_enunciador": "propia",
    }
    assert RespuestaPolifoniaC7P6.model_validate({"voces": [sample]}).voces
    with pytest.raises(ValidationError):
        RespuestaPolifoniaC7P6.model_validate(
            {"voces": [{**sample, "relacion_enunciador": "distanciamiento"}]}
        )
    with pytest.raises(ValidationError):
        RespuestaPolifoniaC7P6.model_validate({"voces": [{**sample, "tipo_voz": "voz_citada"}]})
    # P4 sigue analizando el error histórico para el diagnóstico contractual.
    assert RespuestaPolifoniaC7.model_validate(
        {"voces": [{**sample, "relacion_enunciador": "distanciamiento"}]}
    ).voces


def test_p6_prompt_separa_voces_y_posturas_sin_sobreajuste() -> None:
    own = sistemas_perfil("integrado")
    examples = sistemas_perfil("integrado_ejemplos")
    old = sistemas_perfil("base")
    assert own[2] == VERSION_PROMPT_INTEGRADO
    assert examples[2] == VERSION_PROMPT_INTEGRADO_EJEMPLOS
    assert own[0] != old[0] and own[1].startswith(old[1])
    assert examples[0].startswith(own[0]) and examples[1].startswith(own[1])
    assert "Una voz no requiere valoración" in own[0]
    assert "toma de posición sin acto de habla referido" not in own[0]
    assert "descriptivos" in own[0]
    assert "inferirse" in own[1]
    assert "orientacion=indeterminada" in own[1]
    assert "destino de fondos" not in own[0] + own[1] + examples[0] + examples[1]
    assert "La portavoz dijo que la tarifa bajará" not in examples[0]
    assert "El fondo cubrirá gastos administrativos" not in examples[1]
    assert len(examples[0]) < 4500 and len(examples[1]) < 4500


def test_p6_selecciona_schema_s3_solo_en_condiciones_nuevas(tmp_path: Path) -> None:
    db = tmp_path / "corpus.sqlite"
    _fixture(db)
    for perfil, version in (
        ("integrado", VERSION_PROMPT_INTEGRADO),
        ("integrado_ejemplos", VERSION_PROMPT_INTEGRADO_EJEMPLOS),
    ):
        backend = FakeBackend()
        salida = tmp_path / perfil
        result = inferir_abierto(db, salida, backend, perfil=perfil)
        assert result == {"unidades": 3, "posiciones": 1, "voces": 1, "incidencias": 0}
        manifest = json.loads((salida / "manifest.json").read_text(encoding="utf-8"))
        assert manifest["perfil"] == perfil
        assert manifest["prompt"] == version
        assert manifest["schema"] == VERSION_SCHEMA_INTEGRADO
        assert manifest["schema_polifonia"] == VERSION_SCHEMA_INTEGRADO
        assert manifest["schema_posicionamientos"] == VERSION_SCHEMA
        assert _rows(salida / "posiciones_abiertas.csv")[0]["voz_ref"] == "V1"
        assert backend.requests[0][0] == sistemas_perfil(perfil)[0]


def test_p7_sanea_delimitadores_de_marca_propia_sin_inventar_voces() -> None:
    text = "La relatora afirmó que el informe está listo. Desde mi punto de vista, es útil."
    own = TramoVozC7(
        fragmento="Desde mi punto de vista, es útil.",
        voz="enunciador",
        tipo_voz="enunciador",
        marca_atribucion='"Desde mi punto de vista"',
        procedencia_marca="ausente",
        relacion_enunciador="propia",
    )
    normalized, state = resolver_marca_p7(own, text, "")
    assert state == "corregida"
    assert normalized.marca_atribucion == "Desde mi punto de vista"
    assert normalized.procedencia_marca == "unidad"
    assert validar_tramo(normalized, text, "") is None
    for empty in ('"', "'", '""', "''"):
        normalized, state = resolver_marca_p7(
            own.model_copy(update={"marca_atribucion": empty}), text, ""
        )
        assert state == "corregida"
        assert normalized.marca_atribucion == ""
        assert normalized.procedencia_marca == "ausente"
    own_full = own.model_copy(update={"marca_atribucion": '"Desde mi punto de vista, es útil."'})
    assert resolver_marca_p7(own_full, text, "")[0].marca_atribucion == ""


def test_p7_no_sanea_marcas_ajenas_sin_evidencia() -> None:
    foreign = TramoVozC7(
        fragmento="el informe está listo",
        voz="relatora",
        tipo_voz="voz_citada",
        marca_atribucion='""',
        procedencia_marca="ausente",
        relacion_enunciador="reproduccion",
    )
    result, _ = resolver_marca_p7(foreign, "La relatora afirmó que el informe está listo.", "")
    assert validar_tramo(result, "La relatora afirmó que el informe está listo.", "") == (
        "marca_declarada_ausente"
    )


def test_p7_perfil_acotado_y_schema_s3(tmp_path: Path) -> None:
    system_voices, system_positions, version = sistemas_perfil("integrado_corregido")
    assert version == VERSION_PROMPT_CORREGIDO
    assert "Una voz no requiere valoración" in system_voices
    assert "marco de cita" in system_voices
    assert "perspectiva" in system_voices
    assert "otro actor" in system_positions
    assert "voz_ref" in system_positions
    assert "destino de fondos" not in system_voices + system_positions
    assert len(system_voices) < 4200 and len(system_positions) < 3600

    db = tmp_path / "corpus.sqlite"
    _fixture(db)

    class BudgetBackend(FakeBackend):
        budgets: list[int]

        def __init__(self) -> None:
            super().__init__()
            self.budgets = []

        def generate(self, system: str, user: str, **kwargs: object) -> LLMResponse:
            self.budgets.append(int(kwargs["max_tokens"]))
            return super().generate(system, user, **kwargs)

    backend = BudgetBackend()
    out = tmp_path / "salida"
    result = inferir_abierto(db, out, backend, perfil="integrado_corregido")
    assert result == {"unidades": 3, "posiciones": 1, "voces": 1, "incidencias": 0}
    assert backend.budgets == [800, 900] * 3
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["prompt"] == VERSION_PROMPT_CORREGIDO
    assert manifest["schema_polifonia"] == VERSION_SCHEMA_INTEGRADO
    assert manifest["schema_posicionamientos"] == VERSION_SCHEMA


def test_p8_perfil_independiente_y_contrato_estable(tmp_path: Path) -> None:
    voices, positions, version = sistemas_perfil("integrado_p8")
    old_voices, old_positions, old_version = sistemas_perfil("integrado_corregido")
    assert version == VERSION_PROMPT_P8 == "C7-OPEN-P8"
    assert old_version == VERSION_PROMPT_CORREGIDO
    assert voices != old_voices and positions != old_positions
    assert "Una voz es un origen enunciativo" in voices
    assert "introduce, articula o comenta" in voices
    assert "valoraci" not in voices.split("Para cada predicación de la unidad", 1)[1]
    assert "participantes" in voices and "enunciador" in voices
    assert "objeto según el alcance" in positions
    assert "valoraciones implícitas sustentadas" in positions
    assert "justificación" in positions
    assert "destino de fondos" not in voices + positions
    assert len(voices) < 4300 and len(positions) < 3800

    db = tmp_path / "corpus.sqlite"
    _fixture(db)

    class BackendConPresupuesto(FakeBackend):
        def __init__(self) -> None:
            super().__init__()
            self.budgets: list[int] = []

        def generate(self, system: str, user: str, **kwargs: object) -> LLMResponse:
            self.budgets.append(int(kwargs["max_tokens"]))
            return super().generate(system, user, **kwargs)

    backend = BackendConPresupuesto()
    out = tmp_path / "salida"
    result = inferir_abierto(db, out, backend, perfil="integrado_p8")
    assert result == {"unidades": 3, "posiciones": 1, "voces": 1, "incidencias": 0}
    assert backend.budgets == [800, 900] * 3
    manifest = json.loads((out / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["prompt"] == VERSION_PROMPT_P8
    assert manifest["schema_polifonia"] == VERSION_SCHEMA_INTEGRADO
    assert manifest["schema_posicionamientos"] == VERSION_SCHEMA
    assert backend.requests[0][0] == voices
    assert backend.requests[1][0] == positions
    assert _rows(out / "posiciones_abiertas.csv")[0]["voz_ref"] == "V1"


def test_perfil_desconocido_se_rechaza_antes_de_inferir(tmp_path: Path) -> None:
    import pytest

    db = tmp_path / "corpus.sqlite"
    _fixture(db)
    backend = FakeBackend()
    with pytest.raises(ValueError, match="Perfil C7-CX1 desconocido"):
        inferir_abierto(db, tmp_path / "salida", backend, perfil="inventado")
    assert backend.requests == []


def test_polifonia_rechaza_relaciones_incoherentes_y_normalizacion_insegura() -> None:
    own = TramoVozC7(
        fragmento="Me opongo a la reforma",
        voz="enunciador",
        tipo_voz="enunciador",
        marca_atribucion="",
        procedencia_marca="ausente",
        relacion_enunciador="adhesion",
    )
    assert validar_tramo(own, "Me opongo a la reforma", "") == ("enunciador_con_relacion_ajena")
    foreign = own.model_copy(update={"tipo_voz": "otro_actor", "relacion_enunciador": "propia"})
    assert validar_tramo(foreign, "Me opongo a la reforma", "") == ("voz_ajena_con_relacion_propia")
    quoted = own.model_copy(
        update={
            "tipo_voz": "voz_citada",
            "relacion_enunciador": "reproduccion",
            "marca_atribucion": "ninguna",
        }
    )
    result, diagnostic = resolver_marca(quoted, "Me opongo a la reforma", "")
    assert diagnostic == "sin_correspondencia_literal"
    assert result.marca_atribucion == "ninguna"
    own_literal = own.model_copy(update={"marca_atribucion": "ninguna"})
    result, _ = resolver_marca(own_literal, "No queda ninguna opción de reforma", "")
    assert result.marca_atribucion == "ninguna"


def test_c7_cx1_rechaza_voz_ref_no_validada_sin_reasignarla(tmp_path: Path) -> None:
    db = tmp_path / "corpus.sqlite"
    _fixture(db)
    voice = TramoVozC7(
        fragmento="La reforma educativa es injusta",
        voz="senadora",
        tipo_voz="voz_citada",
        marca_atribucion="La senadora afirmó",
        procedencia_marca="unidad",
        relacion_enunciador="reproduccion",
    )
    backend = ControlledBackend(
        [voice],
        [
            PosicionAbierta(
                voz_ref=ref,
                objeto_raw="reforma educativa",
                ancla_objeto="reforma educativa",
                evidencia="La reforma educativa es injusta",
                justificacion="La valoración negativa corresponde a la fuente citada.",
                orientacion="desfavorable",
            )
            for ref in ("V0", "V9", "V1")
        ],
    )
    output = tmp_path / "salida"
    report = inferir_abierto(db, output, backend, selected_keys={("b", 0)})
    assert report == {"unidades": 1, "posiciones": 1, "voces": 1, "incidencias": 2}
    assert [row["motivo"] for row in _rows(output / "incidencias.csv")] == [
        "0:voz_ref_desconocida",
        "1:voz_ref_desconocida",
    ]
    assert _rows(output / "posiciones_abiertas.csv")[0]["voz_ref"] == "V1"
    assert '"voz_ref": "V1"' in backend.requests[1][1]
    assert '"voz_ref": "V0"' not in backend.requests[1][1]


def test_c7_cx1_evidencia_de_otra_voz_no_se_proyecta(tmp_path: Path) -> None:
    db = tmp_path / "corpus.sqlite"
    _fixture(db)
    with sqlite3.connect(db) as con:
        con.execute(
            "UPDATE frases SET frase=? WHERE codigo='b'",
            (
                "La senadora afirmó: 'La reforma educativa es injusta'. "
                "El diputado declaró: 'La reforma educativa es necesaria'.",
            ),
        )
    backend = ControlledBackend(
        [
            TramoVozC7(
                fragmento=f"La reforma educativa es {adjective}",
                voz=who,
                tipo_voz="voz_citada",
                marca_atribucion=mark,
                procedencia_marca="unidad",
                relacion_enunciador="reproduccion",
            )
            for who, mark, adjective in (
                ("senadora", "La senadora afirmó", "injusta"),
                ("diputado", "El diputado declaró", "necesaria"),
            )
        ],
        [
            PosicionAbierta(
                voz_ref="V1",
                objeto_raw="reforma educativa",
                ancla_objeto="reforma educativa",
                evidencia="La reforma educativa es necesaria",
                justificacion="La fuente valora positivamente la reforma.",
                orientacion="favorable",
            )
        ],
    )
    output = tmp_path / "salida"
    result = inferir_abierto(db, output, backend, selected_keys={("b", 0)})
    assert result["voces"] == 2
    assert result["posiciones"] == 0
    assert _rows(output / "incidencias.csv")[0]["motivo"] == "0:evidencia_fuera_de_voz"


def test_c7_cx1_catalogo_vacio_no_fabrica_enunciador(tmp_path: Path) -> None:
    db = tmp_path / "corpus.sqlite"
    _fixture(db)
    backend = ControlledBackend(
        [],
        [
            PosicionAbierta(
                voz_ref="V0",
                objeto_raw="reforma educativa",
                ancla_objeto="reforma educativa",
                evidencia="La reforma educativa es indispensable",
                justificacion="Se presenta una valoración favorable.",
                orientacion="favorable",
            )
        ],
    )
    output = tmp_path / "salida"
    result = inferir_abierto(db, output, backend, selected_keys={("a", 0)})
    assert result["voces"] == 0
    assert result["posiciones"] == 0
    assert _rows(output / "incidencias.csv")[0]["motivo"] == "0:voz_ref_desconocida"
    assert '"[]"' not in backend.requests[1][1]


def test_c7_cx1_marca_contextual_deriva_de_polifonia(tmp_path: Path) -> None:
    db = tmp_path / "corpus.sqlite"
    _fixture(db)
    with sqlite3.connect(db) as con:
        con.execute("UPDATE frases SET frase='La senadora afirmó su rechazo.' WHERE codigo='a'")
        con.execute("UPDATE frases SET frase='La reforma educativa es injusta.' WHERE codigo='b'")
    backend = ControlledBackend(
        [
            TramoVozC7(
                fragmento="La reforma educativa es injusta",
                voz="senadora",
                tipo_voz="voz_citada",
                marca_atribucion="La senadora afirmó",
                procedencia_marca="contexto",
                relacion_enunciador="reproduccion",
            )
        ],
        [
            PosicionAbierta(
                voz_ref="V1",
                objeto_raw="reforma educativa",
                ancla_objeto="reforma educativa",
                evidencia="La reforma educativa es injusta",
                justificacion="La valoración negativa se atribuye a la senadora.",
                orientacion="desfavorable",
            )
        ],
    )
    output = tmp_path / "salida"
    result = inferir_abierto(db, output, backend, selected_keys={("b", 0)})
    assert result["incidencias"] == 0
    row = _rows(output / "posiciones_abiertas.csv")[0]
    assert row["alerta"] == "marca_contextual_revisar"
    assert row["marca_voz"] == "La senadora afirmó"


def test_vecindad_discurso_y_articulo_no_mezcla_documentos(tmp_path: Path) -> None:
    db = tmp_path / "corpus.sqlite"
    _fixture(db)
    with sqlite3.connect(db) as con:
        con.execute(
            "INSERT INTO frases VALUES(?,?,?)",
            ("a", 1, "Esta medida beneficia a los estudiantes."),
        )
    rows = leer_matrices(db)["unidades"]
    for genre in ("discurso_presidencial", "articulo_periodistico"):
        local = [{**row, "genero": genre} for row in rows]
        contexts = _marcos(db, local, vecindad="anterior_y_posterior")
        _, previous, _ = contexts[("a", 1)]
        _, following, _ = contexts[("a", 0)]
        assert "reforma educativa" in previous
        assert "beneficia a los estudiantes" in following
        assert "Hoy llovió" not in previous + following


def test_ablacion_vecindad_elimina_contexto_anterior(tmp_path: Path) -> None:
    db = tmp_path / "corpus.sqlite"
    _fixture(db)
    with sqlite3.connect(db) as con:
        con.execute(
            "INSERT INTO frases VALUES(?,?,?)",
            ("a", 1, "Esto requiere atención."),
        )
    rows = [{**row, "genero": "discurso_presidencial"} for row in leer_matrices(db)["unidades"]]
    sin_contexto = _marcos(db, rows, vecindad="ninguna")
    anterior = _marcos(db, rows, vecindad="anterior")
    assert sin_contexto[("a", 1)][1] == ""
    assert "reforma educativa" in anterior[("a", 1)][1]
    assert anterior[("a", 0)][1] == ""  # No anticipa la frase posterior.


def test_normalizacion_no_fusiona_referentes_distintos() -> None:
    rows = candidatos_normalizacion(
        [
            {"objeto_raw": "La reforma educativa"},
            {"objeto_raw": "la  reforma EDUCATIVA"},
            {"objeto_raw": "el Gobierno"},
        ]
    )
    assert len(rows) == 2
    assert sorted(row["ocurrencias"] for row in rows) == [1, 2]
    assert all(row["estado"] == "pendiente_revision" for row in rows)


class FakeSummarizerBackend:
    def __init__(self) -> None:
        self.users: list[str] = []

    def generate(self, system: str, user: str, **kwargs: object) -> LLMResponse:
        self.users.append(user)
        return LLMResponse(
            parsed=None,
            raw="Describe la reforma educativa.",
            usage=TokenUsage(4, 5),
            latency_ms=1.0,
            model_alias="fake",
            cache_hit=False,
            finish_reason="stop",
        )


def test_summarizer_delimita_contexto_hilo() -> None:
    import emoparse.pipeline  # noqa: F401 - inicializa el paquete (runner) antes del agente
    from emoparse.agents.summarizer import SummarizerAgent

    backend = FakeSummarizerBackend()
    result = SummarizerAgent(backend).run(
        pd.DataFrame(
            [
                {
                    "codigo": "post",
                    "contenido": "Rechazo la medida.",
                    "contexto_hilo": "@otra cuenta: propuso la medida",
                }
            ]
        )
    )
    assert result.iloc[0]["resumen_global"] == "Describe la reforma educativa."
    assert "CONTEXTO CONVERSACIONAL" in backend.users[0]
    assert "TEXTO DE LA UNIDAD A RESUMIR:\nRechazo la medida." in backend.users[0]
