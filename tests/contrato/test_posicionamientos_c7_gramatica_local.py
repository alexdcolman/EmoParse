"""C7: límites exactos de cadenas y aislamiento de la gramática del pipeline."""

from __future__ import annotations

import json

import httpx
import pytest

from emoparse.analysis.posicionamientos import Posicion, RespuestaPosiciones
from emoparse.analysis.posicionamientos_gramatica import (
    VERSION_GBNF_C7,
    LlamaServerC7,
    gramatica_c7,
)
from emoparse.core.backend.llama_server import LlamaServerBackend
from emoparse.core.grammar import schema_to_gbnf


def test_c7_gbnf_acepta_marca_vacia_sin_cambiar_posicion() -> None:
    grammar = gramatica_c7(RespuestaPosiciones)
    shared = schema_to_gbnf(RespuestaPosiciones)
    assert VERSION_GBNF_C7 == "C7-GBNF-3"
    assert "posiciones" in RespuestaPosiciones.model_json_schema()["properties"]
    assert r"\"marca_voz\"" in grammar
    assert "c7-bounded-marca-voz ::= " in grammar
    assert 'c7-bounded-marca-voz ::= "\\"" (strchar c7-tail-109)? "\\""' in grammar
    assert "string-max-1-110 ::=" in shared
    assert "c7-bounded-marca-voz" not in shared
    assert 'c7-bounded-voz ::= "\\"" strchar c7-tail-109 "\\""' in grammar
    valid = {
        "orientacion": "desfavorable",
        "voz": "enunciador",
        "tipo_voz": "enunciador",
        "evidencia": "Me opongo al gobierno.",
        "marca_voz": "",
        "justificacion": "El enunciador se opone explícitamente.",
    }
    assert Posicion.model_validate(valid).marca_voz == ""
    assert Posicion.model_validate({**valid, "justificacion": "x" * 230}).justificacion == "x" * 230
    assert Posicion.model_validate({**valid, "justificacion": "x" * 400}).justificacion == "x" * 400
    with pytest.raises(ValueError):
        Posicion.model_validate({**valid, "justificacion": "x" * 401})


def test_c7_gbnf_preserva_topes_exactos_y_no_blancos_consecutivos() -> None:
    grammar = gramatica_c7(RespuestaPosiciones)
    assert 'c7-bounded-evidencia ::= "\\"" strchar c7-tail-349 "\\""' in grammar
    assert 'c7-bounded-justificacion ::= "\\"" strchar c7-tail-399 "\\""' in grammar
    assert "c7-tail-1 ::= (strchar)?" in grammar
    assert "c7-tail-2 ::= (strchar c7-tail-1 | strsep strchar)?" in grammar
    assert "c7-tail-349 ::= (strchar c7-tail-348 | strsep strchar c7-tail-347)?" in grammar
    rules = [line.partition(" ::=")[0] for line in grammar.splitlines() if " ::=" in line]
    assert len(rules) == len(set(rules))
    assert "c7-tail-399 ::= (strchar c7-tail-398 | strsep strchar c7-tail-397)?" in grammar
    assert len([rule for rule in rules if rule.startswith("c7-tail-")]) == 399


def test_c7_backend_envia_su_gramatica_sin_modificar_backend_compartido() -> None:
    expected = gramatica_c7(RespuestaPosiciones)
    shared = LlamaServerBackend("general", {"base_url": "http://test", "timeout": 1})
    try:
        assert shared._get_grammar(RespuestaPosiciones) == schema_to_gbnf(RespuestaPosiciones)
    finally:
        shared.close()

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert body["grammar"] == expected
        assert body["temperature"] == 0.0
        return httpx.Response(
            200,
            json={
                "choices": [{"message": {"content": '{"posiciones":[]}'}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 5, "completion_tokens": 8},
            },
        )

    backend = LlamaServerC7("c7-test", {"base_url": "http://test", "timeout": 1})
    backend._http.close()
    backend._http = httpx.Client(
        base_url="http://test", transport=httpx.MockTransport(handler), timeout=1
    )
    try:
        answer = backend.generate(
            "Sistema", "Ayer llovió.", schema=RespuestaPosiciones, temperature=0.0
        )
    finally:
        backend.close()
    assert isinstance(answer.parsed, RespuestaPosiciones)
    assert answer.parsed.posiciones == []
