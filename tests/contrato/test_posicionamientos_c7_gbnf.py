"""C7: gramática expresiva, abstención y voz marcada sin LLM real."""

from __future__ import annotations

import json

import httpx
import pytest

from emoparse.analysis.posicionamientos import Posicion, RespuestaPosiciones, _verificar_entrada
from emoparse.core.backend.llama_server import LlamaServerBackend
from emoparse.core.grammar import schema_to_gbnf


def test_c7_gramatica_incluye_posiciones_y_marca_de_voz() -> None:
    grammar = schema_to_gbnf(RespuestaPosiciones)
    assert r"\"posiciones\"" in grammar
    assert r"\"marca_voz\"" in grammar
    assert "Posicion ::=" in grammar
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


@pytest.mark.parametrize(
    ("texto", "propuestas"),
    [
        ("Ayer llovió.", []),
        (
            "Me opongo al gobierno de Javier Milei.",
            [
                {
                    "orientacion": "desfavorable",
                    "voz": "enunciador",
                    "tipo_voz": "enunciador",
                    "evidencia": "Me opongo al gobierno de Javier Milei.",
                    "marca_voz": "",
                    "justificacion": "Rechazo explícito del objeto.",
                }
            ],
        ),
        (
            "La senadora dijo: 'Me opongo a la reforma'.",
            [
                {
                    "orientacion": "desfavorable",
                    "voz": "la senadora",
                    "tipo_voz": "voz_citada",
                    "evidencia": "Me opongo a la reforma",
                    "marca_voz": "La senadora",
                    "justificacion": "Rechazo atribuido a una voz citada.",
                }
            ],
        ),
    ],
)
def test_c7_http_schema_y_validacion_literal(texto: str, propuestas: list[dict[str, str]]) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        assert r"\"posiciones\"" in body["grammar"]
        assert r"\"marca_voz\"" in body["grammar"]
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": json.dumps({"posiciones": propuestas}),
                        },
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 30, "completion_tokens": 25},
            },
        )

    backend = LlamaServerBackend("c7-test", {"base_url": "http://test", "timeout": 1})
    backend._http.close()
    transport = httpx.MockTransport(handler)
    backend._http = httpx.Client(base_url="http://test", transport=transport, timeout=1)
    try:
        answer = backend.generate("Sistema", texto, schema=RespuestaPosiciones)
    finally:
        backend.close()
    assert isinstance(answer.parsed, RespuestaPosiciones)
    assert len(answer.parsed.posiciones) == len(propuestas)
    assert answer.usage.completion_tokens == 25
    assert all(_verificar_entrada(texto, p) is None for p in answer.parsed.posiciones)
