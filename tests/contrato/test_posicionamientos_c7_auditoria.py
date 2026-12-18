"""Auditoría C7: trazas, rechazos y errores completos, sin cambiar aceptación."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import httpx
import pytest

from emoparse.analysis.posicionamientos import Objeto, Posicion, RespuestaPosiciones, inferir
from emoparse.analysis.posicionamientos_auditoria import (
    LlamaServerAuditoriaC7,
    diagnostico_literal,
)
from emoparse.analysis.posicionamientos_gramatica import VERSION_GBNF_C7, gramatica_c7
from emoparse.core.backend.base import LLMResponse, TokenUsage
from tests.andamio.test_posicionamientos_c7 import FakeBackend, _fixture


def _jsonl(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _datos(out: Path) -> tuple[list[dict], list[dict], list[dict]]:
    return (
        _jsonl(out / "auditoria_solicitudes.jsonl"),
        _jsonl(out / "auditoria_propuestas.jsonl"),
        _jsonl(out / "auditoria_incidencias.jsonl"),
    )


def test_auditoria_incluye_aceptadas_abstenciones_e_integridad(tmp_path: Path) -> None:
    db, out = tmp_path / "r.sqlite", tmp_path / "out"
    _fixture(db)
    source = db.read_bytes()
    result = inferir(db, out, [Objeto("edu", "Escuela")], FakeBackend(), auditoria=True)
    assert result == {"unidades": 3, "propuestas": 2, "errores": 0}
    assert db.read_bytes() == source
    calls, positions, incidents = _datos(out)
    assert len([row for row in calls if row["evento"] == "inicio_solicitud"]) == 3
    assert len([row for row in calls if row["evento"] == "fin_solicitud"]) == 3
    assert len(positions) == 2
    assert not incidents
    assert {row["resultado"] for row in positions} == {"aceptada"}
    assert any(row.get("numero_propuestas") == 0 for row in calls)
    assert (out / "gramatica_c7.gbnf").is_file()
    assert (out / "gramatica_c7.gbnf").read_text(encoding="utf-8") == gramatica_c7(
        RespuestaPosiciones
    )
    assert (
        next(row for row in calls if row["evento"] == "preflight_ok")["gramatica_version"]
        == VERSION_GBNF_C7
    )
    manifest = json.loads((out / "manifest_auditoria.json").read_text(encoding="utf-8"))
    assert manifest["version"] == "C7-AUDIT-1"
    assert manifest["conteos"]["solicitudes_cerradas"] == 3
    for name, digest in manifest["sha256"].items():
        assert hashlib.sha256((out / name).read_bytes()).hexdigest() == digest
    assert not (tmp_path / "out.auditoria_en_curso").exists()


def test_auditoria_no_modifica_resultado_si_hay_rechazo(tmp_path: Path) -> None:
    db = tmp_path / "r.sqlite"
    _fixture(db)
    plain = tmp_path / "plain"
    traced = tmp_path / "traced"
    backend = FakeBackend(bad=True)
    result_plain = inferir(db, plain, [Objeto("edu", "Escuela")], backend)
    result_audit = inferir(
        db, traced, [Objeto("edu", "Escuela")], FakeBackend(bad=True), auditoria=True
    )
    assert result_plain == result_audit
    for name in (
        "posiciones.csv",
        "unidades_evaluadas.csv",
        "errores.csv",
        "revisiones.csv",
        "series.csv",
        "series_voces.csv",
        "manifest.json",
    ):
        assert (plain / name).read_bytes() == (traced / name).read_bytes()
    _, positions, incidents = _datos(traced)
    rejected = [row for row in positions if row["resultado"] == "rechazada"]
    assert len(rejected) == 1
    assert rejected[0]["propuesta_original"]["evidencia"] == "frase inventada"
    assert rejected[0]["validaciones_independientes"]["reglas"]["evidencia_ausente_del_texto"]
    assert incidents[0]["causa"] == "evidencia_ausente_del_texto"
    assert not (plain / "manifest_auditoria.json").exists()


def test_todas_las_validaciones_sin_cambiar_rechazo_principal() -> None:
    result = diagnostico_literal("Texto de referencia", "inventado", "otro invento", "voz_citada")
    assert result["reglas"] == {
        "evidencia_ausente_del_texto": True,
        "marca_voz_ausente_del_texto": True,
        "voz_ajena_sin_marca": False,
    }
    assert result["evidencia"]["rango_literal"] is None
    assert result["marca_voz"]["rango_literal"] is None
    empty = diagnostico_literal("Palabras de Marta", "Palabras", "", "voz_citada")
    assert empty["reglas"]["voz_ajena_sin_marca"] is True


class BadEvidenceBackend(FakeBackend):
    def generate(self, system: str, user: str, **kwargs: object) -> LLMResponse:
        return LLMResponse(
            parsed=RespuestaPosiciones(
                posiciones=[
                    Posicion(
                        orientacion="desfavorable",
                        voz="Marta",
                        tipo_voz="voz_citada",
                        evidencia="una evidencia inventada",
                        marca_voz="nombre inventado",
                        justificacion="Ejemplo de fallo doble",
                    )
                ]
            ),
            raw='{"posiciones": []}',
            usage=TokenUsage(10, 5),
            latency_ms=4.0,
            model_alias=self.alias,
            cache_hit=False,
            finish_reason="stop",
        )


def test_doble_fallo_preserva_campos_y_reglas(tmp_path: Path) -> None:
    db = tmp_path / "r.sqlite"
    _fixture(db)
    out = tmp_path / "out"
    result = inferir(db, out, [Objeto("obj", "Descripción")], BadEvidenceBackend(), auditoria=True)
    assert result["errores"] == 3
    _, proposals, incidents = _datos(out)
    assert len(proposals) == 3
    assert len(incidents) == 3
    assert all(p["causa_principal"] == "evidencia_ausente_del_texto" for p in proposals)
    assert all(
        p["validaciones_independientes"]["reglas"]["marca_voz_ausente_del_texto"] for p in proposals
    )
    assert all(i["propuesta_original"]["marca_voz"] == "nombre inventado" for i in incidents)


def _real_backend(handler) -> LlamaServerAuditoriaC7:
    backend = LlamaServerAuditoriaC7(
        "modelo-c7", {"base_url": "http://127.0.0.1:8080", "no_think": True}
    )
    backend._http.close()
    backend._http = httpx.Client(
        transport=httpx.MockTransport(handler), base_url="http://127.0.0.1:8080"
    )
    backend._http.event_hooks["response"].append(backend._on_response)
    return backend


def test_http_real_capturado_y_tokens(tmp_path: Path) -> None:
    db = tmp_path / "r.sqlite"
    _fixture(db)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        if request.url.path in {"/slots", "/props"}:
            return httpx.Response(404, json={"error": "no disponible"})
        payload = json.loads(request.content)
        assert "grammar" in payload
        assert payload["grammar"] == gramatica_c7(RespuestaPosiciones)
        assert payload["max_tokens"] == 1100
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": '{"posiciones": []}',
                            "reasoning_content": "",
                        },
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 300, "completion_tokens": 8},
                "timings": {"prompt_ms": 1.0},
            },
        )

    backend = _real_backend(handler)
    try:
        inferir(
            db,
            tmp_path / "out",
            [Objeto("obj", "Descripción")],
            backend,
            max_unidades=1,
            auditoria=True,
        )
    finally:
        backend.close()
    requests, proposals, incidents = _datos(tmp_path / "out")
    reply = next(row for row in requests if row["evento"] == "respuesta_http")
    assert reply["estado_http"] == 200
    assert reply["respuesta_original"]["usage"]["completion_tokens"] == 8
    assert next(row for row in requests if row["evento"] == "fin_solicitud")[
        "tokens_observados"
    ] == {"prompt": 300, "completion": 8}
    assert proposals == incidents == []


@pytest.mark.parametrize("failure", ["http", "no_json", "malformed", "length", "timeout"])
def test_fallos_de_http_generacion_y_schema_quedan_registrados(
    tmp_path: Path, failure: str
) -> None:
    db = tmp_path / "r.sqlite"
    _fixture(db)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/health":
            return httpx.Response(200, json={"status": "ok"})
        if request.url.path in {"/slots", "/props"}:
            return httpx.Response(404, json={"error": "no disponible"})
        if failure == "timeout":
            raise httpx.ReadTimeout("timeout de prueba", request=request)
        if failure == "http":
            return httpx.Response(503, text="servicio no disponible")
        if failure == "no_json":
            return httpx.Response(200, text="texto sin formato JSON")
        if failure == "length":
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {"content": "", "reasoning_content": "texto"},
                            "finish_reason": "length",
                        }
                    ],
                    "usage": {"prompt_tokens": 12, "completion_tokens": 1100},
                },
            )
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": ""}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 2},
            },
        )

    backend = _real_backend(handler)
    try:
        result = inferir(
            db,
            tmp_path / "out",
            [Objeto("obj", "Descripción")],
            backend,
            max_unidades=1,
            auditoria=True,
        )
    finally:
        backend.close()
    assert result["errores"] == 1
    requests, proposals, incidents = _datos(tmp_path / "out")
    assert proposals == []
    assert any(row["evento"] == "fin_solicitud" for row in requests)
    if failure == "http":
        assert (
            next(row for row in requests if row["evento"] == "respuesta_http_fallida")[
                "estado_http"
            ]
            == 503
        )
    if failure == "malformed":
        assert (
            next(row for row in requests if row["evento"] == "respuesta_http")[
                "respuesta_original"
            ]["usage"]["completion_tokens"]
            == 2
        )
    if failure == "length":
        assert (
            next(row for row in requests if row["evento"] == "respuesta_http")["finish_reason"]
            == "length"
        )
    if failure in {"http", "timeout", "no_json"}:
        assert (
            next(row for row in requests if row["evento"] == "fin_solicitud")["tokens_observados"]
            is None
        )
    assert any(i.get("excepcion", {}).get("traza") for i in incidents)


def test_preflight_invalido_deja_auditoria_sin_fingir_cierre(tmp_path: Path) -> None:
    db = tmp_path / "inexistente.sqlite"
    salida = tmp_path / "out"
    with pytest.raises(ValueError, match="No existe la base"):
        inferir(db, salida, [Objeto("x", "y")], FakeBackend(), auditoria=True)
    stage = tmp_path / "out.auditoria_en_curso"
    assert stage.is_dir()
    state = json.loads((stage / "estado_auditoria.json").read_text())
    assert state["estado"] == "fallo_preflight"
    assert _jsonl(stage / "auditoria_incidencias.jsonl")[0]["fase"] == "preflight"
    assert not salida.exists()


def test_error_de_exportacion_conserva_diario(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from emoparse.analysis import posicionamientos as c7

    db = tmp_path / "r.sqlite"
    _fixture(db)

    def fail(*args, **kwargs):
        raise OSError("disco sin espacio de prueba")

    monkeypatch.setattr(c7, "_csv", fail)
    with pytest.raises(OSError, match="disco sin espacio"):
        inferir(db, tmp_path / "out", [Objeto("x", "y")], FakeBackend(), auditoria=True)
    stage = tmp_path / "out.auditoria_en_curso"
    assert (
        json.loads((stage / "estado_auditoria.json").read_text())["estado"] == "fallo_exportacion"
    )
    assert any(
        row["fase"] == "exportacion" for row in _jsonl(stage / "auditoria_incidencias.jsonl")
    )
    assert not (tmp_path / "out").exists()


def test_interrupcion_conserva_diario_y_declara_estado(tmp_path: Path) -> None:
    db = tmp_path / "r.sqlite"
    _fixture(db)

    def interrupt(current: int, total: int) -> None:
        raise KeyboardInterrupt("interrupción de prueba")

    with pytest.raises(KeyboardInterrupt):
        inferir(
            db,
            tmp_path / "out",
            [Objeto("x", "y")],
            FakeBackend(),
            auditoria=True,
            progress=interrupt,
        )
    stage = tmp_path / "out.auditoria_en_curso"
    assert json.loads((stage / "estado_auditoria.json").read_text())["estado"] == "interrumpida"
    assert _jsonl(stage / "auditoria_solicitudes.jsonl")
    assert any(
        row["fase"] == "interrupcion_o_registro"
        for row in _jsonl(stage / "auditoria_incidencias.jsonl")
    )
